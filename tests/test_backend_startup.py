"""Interactive tools remain responsive while their worker is starting."""
import threading

import pytest
from PySide6.QtCore import QTimer

from repdf.app import DocumentView, MainWindow
from repdf.print_preview import PrintPreviewDialog
from repdf.printing import PrintPage
from test_printing import pdf_printer
from test_renderer import FakeBackend
from test_search import loaded_document, search_pdf


@pytest.mark.parametrize('tool', ['copy', 'annotations', 'png', 'preview', 'print'])
def test_tool_startup_can_be_cancelled_without_waiting_for_backend(qtbot, tmp_path, monkeypatch, tool):
    monkeypatch.setattr(DocumentView, '_queue_all_renders', lambda self: None)
    source = tmp_path / 'source.pdf'
    search_pdf(source)
    window = MainWindow()
    qtbot.addWidget(window)
    doc = loaded_document(window, source)
    window.show()
    started, release = threading.Event(), threading.Event()
    backend = FakeBackend()
    def factory():
        started.set()
        release.wait(5)
        return backend
    modules = {'copy': 'document_text', 'annotations': 'navigation', 'png': 'png_export',
               'preview': 'print_preview', 'print': 'printing'}
    monkeypatch.setattr(f'repdf.{modules[tool]}.start_render_backend', factory)
    if tool == 'copy':
        window.copy_text_action.setChecked(True)
        window.document_text.start(doc)
        cancel = window.document_text.cancel
    elif tool == 'annotations':
        window.navigation.open('annotations')
        cancel = window.navigation.close
    elif tool == 'png':
        window._start_export(tmp_path / 'out.png', image=True)
        cancel = window.png_export.cancel
    else:
        printer = pdf_printer(tmp_path / 'output.pdf')
        pages = [PrintPage(source, 0)]
        if tool == 'preview':
            dialog = PrintPreviewDialog(printer, pages, parent=window)
            qtbot.addWidget(dialog)
            dialog.show()
            cancel = dialog.reject
        else:
            window.print_controller.start(printer, pages, 'fit')
            cancel = window.print_controller.close
    beats = []
    QTimer.singleShot(0, lambda: beats.append(True))
    try:
        qtbot.waitUntil(lambda: started.is_set() and bool(beats))
        if tool == 'png':
            assert window.png_export.progress.isVisible()
        cancel()
    finally:
        release.set()
    qtbot.waitUntil(lambda: backend.stdin.closed)
    assert backend.stdout.closed and backend.stderr.closed
    assert not window._export_running


@pytest.mark.parametrize('tool', ['search', 'annotations', 'preview'])
def test_failed_startup_can_be_retried(qtbot, tmp_path, monkeypatch, tool):
    from repdf.renderer import start_render_backend
    monkeypatch.setattr(DocumentView, '_queue_all_renders', lambda self: None)
    source = tmp_path / 'retry.pdf'
    search_pdf(source)
    window = MainWindow()
    qtbot.addWidget(window)
    doc = loaded_document(window, source)
    window.show()
    calls = []
    def factory():
        calls.append(True)
        if len(calls) == 1:
            raise RuntimeError('temporary startup failure')
        return start_render_backend()
    module = {'search': 'search_panel', 'annotations': 'navigation', 'preview': 'print_preview'}[tool]
    monkeypatch.setattr(f'repdf.{module}.start_render_backend', factory)
    if tool == 'search':
        c = window.search_controller
        c.panel.query.setText('copy')
        c.start()
        qtbot.waitUntil(lambda: bool(c.failures) and not c.pending)
        c.start()
        qtbot.waitUntil(lambda: not c.pending, timeout=10000)
        assert not c.failures and c.panel.files.topLevelItemCount() == 1
    elif tool == 'annotations':
        nav = window.navigation
        nav.open('annotations')
        qtbot.waitUntil(lambda: len(calls) == 1 and nav.annotation_service.unavailable and not nav.requests)
        nav.show_document()
        qtbot.waitUntil(lambda: doc.annotations is not None, timeout=10000)
    else:
        dialog = PrintPreviewDialog(pdf_printer(tmp_path / 'output.pdf'), [PrintPage(source, 0)], parent=window)
        qtbot.addWidget(dialog)
        dialog.show()
        qtbot.waitUntil(lambda: len(calls) == 1 and '無法' in dialog.status.text())
        dialog.show_page(0)
        qtbot.waitUntil(lambda: not dialog.canvas.image.isNull(), timeout=10000)
    assert len(calls) == 2
