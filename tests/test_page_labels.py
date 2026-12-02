import io
import json
from contextlib import closing

import pytest
import pypdfium2 as pdfium
from pypdf import PdfWriter
from pypdf.constants import PageLabelStyle
from PySide6.QtCore import Qt

from repdf.app import MainWindow
from repdf.pdf_navigation import read_page_label, resolve_destination
from repdf.render_worker import render_document
from test_page_number import enter
from test_page_view import settled


def labeled_pdf(path, count=4, prefix='3-', password=None):
    writer = PdfWriter()
    for _ in range(count):
        writer.add_blank_page(300, 400)
    writer.set_page_label(0, 1, style=PageLabelStyle.LOWERCASE_ROMAN, start=1)
    writer.set_page_label(2, count - 1, style=PageLabelStyle.DECIMAL, start=1)
    if count == 4:
        writer.set_page_label(3, 3, style=PageLabelStyle.DECIMAL, prefix=prefix, start=6)
    if password:
        writer.encrypt(password, algorithm='AES-256')
    writer.write(path)


def test_page_labels_are_read_on_demand_and_not_invented(tmp_path, monkeypatch):
    path = tmp_path / 'labels.pdf'
    labeled_pdf(path, prefix='附錄-', password='secret')
    with closing(pdfium.PdfDocument(str(path), password='secret')) as document:
        assert [read_page_label(document, i) for i in range(4)] == ['i', 'ii', '1', '附錄-6']
        destination = resolve_destination(document, {'page': 3})
        assert destination['page_label'] == '附錄-6'
        def fail(*args, **kwargs):
            raise AssertionError('Loading a page was unnecessary')
        with monkeypatch.context() as context:
            context.setattr(pdfium.PdfDocument, '__getitem__', fail)
            assert read_page_label(document, 0) == 'i'
    writer = PdfWriter()
    writer.add_blank_page(300, 400)
    writer.write(tmp_path / 'no-labels.pdf')
    with closing(pdfium.PdfDocument(str(tmp_path / 'no-labels.pdf'))) as document:
        assert read_page_label(document, 0) is None


def test_render_protocol_includes_only_requested_page_labels(tmp_path):
    path = tmp_path / 'labels.pdf'
    labeled_pdf(path)
    output = io.StringIO()
    render_document(path, 1, tmp_path, 42, output, pages=[1, 3])
    messages = [json.loads(line) for line in output.getvalue().splitlines()]
    assert [(m['page'], m['page_label']) for m in messages] == [(1, 'ii'), (3, '3-6')]


def test_book_page_lookup_uses_labels_and_current_order(tmp_path):
    path = tmp_path / 'duplicate-labels.pdf'
    writer = PdfWriter()
    for _ in range(4):
        writer.add_blank_page(300, 400)
    writer.set_page_label(0, 1, style=PageLabelStyle.DECIMAL, start=1)
    writer.set_page_label(2, 3, style=PageLabelStyle.DECIMAL, start=1)
    writer.write(path)
    with closing(pdfium.PdfDocument(str(path))) as document:
        assert resolve_destination(document, {'page_label': '1'})['page'] == 0
        assert resolve_destination(document, {'page_label': '1', 'page_order': [2, 0, 1, 3]})['page'] == 2
        assert resolve_destination(document, {'page': 3, 'page_label': '1'})['page'] == 3
        with pytest.raises(ValueError, match='找不到書頁'):
            resolve_destination(document, {'page_label': '4'})


def test_book_page_protocol_supports_encrypted_prefixed_and_roman_labels(tmp_path):
    from repdf import render_worker
    source = tmp_path / 'secret-labels.pdf'
    labeled_pdf(source, password='secret')
    requests = [{'type': 'book_page', 'source': str(source), 'password': 'secret',
                 'document_id': 1, 'generation': index,
                 'destination': {'page_label': label, 'page_order': [3, 2, 1, 0]}}
                for index, label in enumerate(('3-6', 'ii'), 1)]
    output = io.StringIO()
    render_worker.serve(io.StringIO('\n'.join(json.dumps(request) for request in requests)), output)
    messages = [json.loads(line) for line in output.getvalue().splitlines()]
    assert [(m['page'], m['page_label']) for m in messages if m['type'] == 'book_page'] == [(3, '3-6'), (1, 'ii')]
    assert [m['generation'] for m in messages if m['type'] == 'done'] == [1, 2]
    assert 'secret' not in output.getvalue()


def load_window(qtbot, path):
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    window.load_pdf(path)
    qtbot.waitUntil(lambda: window.current_document().ready, timeout=10000)
    doc = window.current_document()
    qtbot.waitUntil(lambda: settled(doc), timeout=15000)
    return window, doc


def test_status_label_keeps_original_page_input_and_survives_reorder(qtbot, tmp_path):
    path = tmp_path / '100-pages.pdf'
    labeled_pdf(path, count=100)
    window, doc = load_window(qtbot, path)
    assert window.book_page_input.isVisible()
    assert window.book_page_caption.text() == '書頁'
    assert window.book_page_caption.alignment() & Qt.AlignmentFlag.AlignLeft
    assert window.book_page_input.text() == 'i'
    assert window.book_page_input.alignment() & Qt.AlignmentFlag.AlignRight
    assert window.book_page_separator.isVisible()
    assert window.book_page_separator.size() == window.status_separator.size()
    assert window.book_page_separator.objectName() == window.status_separator.objectName()
    assert window.page_number_caption.text() == 'PDF'
    assert window.page_number_input.text() == '1'
    assert len(doc.page_labels) < 20
    enter(qtbot, window.page_number_input, '10')
    qtbot.keyClick(window.page_number_input, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: doc.focused_page == 9 and settled(doc), timeout=15000)
    assert window.book_page_input.text() == '8'
    assert window.page_number_input.text() == '10'
    doc._move_page(9, 0)
    enter(qtbot, window.page_number_input, '10')
    qtbot.keyClick(window.page_number_input, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: settled(doc), timeout=15000)
    assert doc.page_order[0] == 9
    assert window.book_page_input.text() == '8'
    assert window.page_number_input.text() == '10'
    assert doc.page_labels[0] == 'i'
    window.preview_cache.remove_document(doc.document_id)
    assert doc.page_labels[0] == 'i'
    window.close_tab(window.tabs.indexOf(doc))
    assert not window.book_page_input.isVisible()
    assert not window.book_page_caption.isVisible()
    assert not window.book_page_separator.isVisible()


def test_long_labels_narrow_layout_and_translation(qtbot, tmp_path):
    path = tmp_path / 'long-label.pdf'
    labeled_pdf(path, prefix='附錄<章節>&-' * 40)
    window, doc = load_window(qtbot, path)
    enter(qtbot, window.page_number_input, '4')
    qtbot.keyClick(window.page_number_input, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: doc.focused_page == 3 and settled(doc), timeout=15000)
    window.resize(320, 240)
    qtbot.waitUntil(lambda: window.width() == 320)
    assert window.book_page_input.text() == doc.page_labels[3]
    assert '&lt;' in window.book_page_input.toolTip()
    assert '&amp;' in window.book_page_input.toolTip()
    assert window.page_controls.width() < 320
    assert window.page_number_input.text() == '4'
    window.language_controller.set_mode('en')
    assert window.book_page_caption.toolTip() == 'Book page'
    assert window.book_page_input.accessibleName().startswith('Book page,')
    assert window.page_number_input.text() == '4'


def test_book_label_digit_changes_do_not_move_zoom_controls(qtbot, tmp_path, monkeypatch):
    from PySide6.QtCore import QPoint
    from repdf.app import DocumentView
    from test_search import loaded_document
    monkeypatch.setattr(DocumentView, '_queue_all_renders', lambda self: None)
    source = tmp_path / 'stable-label-width.pdf'
    labeled_pdf(source)
    window = MainWindow()
    qtbot.addWidget(window)
    doc = loaded_document(window, source, 4)
    monkeypatch.setattr(doc, 'preview_page_index', lambda: 0)
    doc.page_labels[1] = '2-2'
    window.show()
    for language in ('zh', 'en'):
        window.language_controller.set_mode(language)
        for width in (1000, 320):
            window.resize(width, 600)
            doc.page_labels[0] = '2-1'
            window._update_page_indicator()
            qtbot.wait(250)
            positions = []
            for label in ('2-1', '2-42', 'loading', None, '2-100', '9999-9999'):
                if label == 'loading':
                    doc.page_labels.pop(0, None)
                else:
                    doc.page_labels[0] = label
                window._update_page_indicator()
                qtbot.wait(50)
                positions.append(tuple(widget.mapTo(window, QPoint()).x() for widget in
                    (window.zoom_display, window.zoom_slider, window.status_separator, window.page_number_input)))
            assert len(set(positions)) == 1, (language, width, positions)


@pytest.mark.parametrize(('label', 'page'), [('3-6', 3), ('ii', 1), ('1', 2)])
def test_enter_book_page_navigates_without_changing_zoom(qtbot, tmp_path, label, page):
    source = tmp_path / 'jump-label.pdf'
    labeled_pdf(source)
    window, doc = load_window(qtbot, source)
    window.zoom_slider.setValue(125)
    enter(qtbot, window.book_page_input, label)
    qtbot.keyClick(window.book_page_input, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: doc.focused_page == page and settled(doc), timeout=15000)
    assert window.book_page_input.text() == label
    assert window.page_number_input.text() == str(page + 1)
    assert doc.zoom == 125 and not doc.fit_mode
    assert not window.book_page_input.hasFocus()
    if label == '3-6':
        doc._move_page(3, 0)
        enter(qtbot, window.book_page_input, 'ii')
        qtbot.keyClick(window.book_page_input, Qt.Key.Key_Return)
        qtbot.waitUntil(lambda: doc.focused_page == 1 and settled(doc), timeout=15000)
        enter(qtbot, window.book_page_input, '3-6')
        qtbot.keyClick(window.book_page_input, Qt.Key.Key_Return)
        qtbot.waitUntil(lambda: doc.focused_page == 3 and settled(doc), timeout=15000)
        assert doc.page_order[0] == 3 and window.page_number_input.text() == '4'


@pytest.mark.parametrize('label', ['', 'missing'])
def test_invalid_book_page_keeps_position_and_escape_restores_value(qtbot, tmp_path, label):
    source = tmp_path / 'invalid-label.pdf'
    labeled_pdf(source)
    window, doc = load_window(qtbot, source)
    before = doc.preview_page_index()
    enter(qtbot, window.book_page_input, label or 'i')
    if not label:
        window.book_page_input.selectAll()
        qtbot.keyClick(window.book_page_input, Qt.Key.Key_Backspace)
    qtbot.keyClick(window.book_page_input, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: ('找不到書頁' if label else '請輸入') in window.statusBar().currentMessage())
    assert doc.preview_page_index() == before
    assert window.book_page_input.hasFocus()
    window._sync_controls()
    assert window.book_page_input.text() == label
    qtbot.keyClick(window.book_page_input, Qt.Key.Key_Escape)
    assert window.book_page_input.text() == 'i'
    assert not window.book_page_input.hasFocus()


def test_cancelled_or_replaced_book_page_request_cannot_jump_later(qtbot, tmp_path, monkeypatch):
    source = tmp_path / 'stale-label.pdf'
    labeled_pdf(source)
    window, doc = load_window(qtbot, source)
    monkeypatch.setattr(window.render_service, 'request_navigation', lambda *args, **kwargs: None)
    for cancel in ('escape', 'edit', 'pdf'):
        enter(qtbot, window.book_page_input, '3-6')
        qtbot.keyClick(window.book_page_input, Qt.Key.Key_Return)
        generation = window._book_page_request[0]
        if cancel == 'escape':
            qtbot.keyClick(window.book_page_input, Qt.Key.Key_Escape)
        elif cancel == 'edit':
            qtbot.keyClicks(window.book_page_input, 'x')
        else:
            enter(qtbot, window.page_number_input, '1')
            qtbot.keyClick(window.page_number_input, Qt.Key.Key_Return)
        assert window._book_page_request is None
        window.navigation.receive({'type': 'book_page', 'generation': generation,
            'page': 3, 'page_label': '3-6', 'width_points': 300, 'height_points': 400, 'point': [0, 0]})
        assert doc.preview_page_index() == 0
