import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox

from repdf.page_selection import PageRangeDialog
from test_navigation import load_window, navigation_pdf


@pytest.mark.parametrize('text', ['', '0', '6', '3-1', '1,', '1,,2', '1-99999999999'])
def test_invalid_range_cannot_be_applied(qtbot, text):
    dialog = PageRangeDialog(None, 5)
    qtbot.addWidget(dialog)
    dialog.range_edit.setText(text)
    assert dialog.error.text()
    assert not dialog.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    dialog.range_edit.setText(' 1, 3-5, 3 ')
    assert dialog.pages == {0, 2, 3, 4}
    assert not dialog.error.text()
    assert dialog.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()


@pytest.mark.parametrize('fullscreen', [False, True])
def test_header_range_replaces_selection_and_cancel_preserves_it(qtbot, tmp_path, fullscreen):
    source = tmp_path / 'range.pdf'
    navigation_pdf(source, count=5)
    window, doc = load_window(qtbot, source)
    doc._move_page(4, 0)
    doc.page_cards[1].checkbox.click()
    if fullscreen:
        window._show_fullscreen_preview()
        viewer = window._fullscreen_preview
        button = next(iter(viewer.range_buttons.values()))
    else:
        button = doc.page_cards[0].range_button

    dialogs = []

    def apply_range():
        dialog = QApplication.activeModalWidget()
        dialogs.append(dialog)
        if isinstance(dialog, PageRangeDialog):
            dialog.range_edit.setText('1,3-5,3')
            qtbot.keyClick(dialog.range_edit, Qt.Key.Key_Return)
        else:
            dialog.reject()

    QTimer.singleShot(0, apply_range)
    button.click()
    assert isinstance(dialogs[0], PageRangeDialog)
    assert doc.selected_pages == {0, 2, 3, 4}
    assert all(card.checkbox.isChecked() == (card.page_index in doc.selected_pages)
               for card in doc.page_cards)
    assert window.output_selection()[0].pages == (4, 0, 2, 3)
    if fullscreen:
        assert all(box.isChecked() == (page in doc.selected_pages)
                   for page, box in viewer.checkboxes.items())

    def cancel_range():
        dialog = QApplication.activeModalWidget()
        dialog.range_edit.setText('2')
        dialog.reject()

    QTimer.singleShot(0, cancel_range)
    button.click()
    assert doc.selected_pages == {0, 2, 3, 4}
    window._set_export_running(True)
    assert not button.isEnabled()
    window._set_export_running(False)
    assert button.isEnabled()


def test_range_only_changes_its_document_without_realizing_all_pages(qtbot, tmp_path, monkeypatch):
    first = tmp_path / 'first.pdf'
    second = tmp_path / 'second.pdf'
    navigation_pdf(first, count=60)
    navigation_pdf(second)
    window, doc = load_window(qtbot, first)
    window.load_pdf(second)
    other = window.current_document()
    qtbot.waitUntil(lambda: other.ready, timeout=10000)
    other.page_cards[1].checkbox.click()
    button = doc.page_cards[0].range_button
    realized = len(doc.page_cards.realized)

    def apply(dialog):
        dialog.range_edit.setText('1,30-60')
        dialog.accept()
        return dialog.result()

    monkeypatch.setattr(PageRangeDialog, 'exec', apply)
    button.click()
    assert doc.selected_pages == {0, *range(29, 60)}
    assert other.selected_pages == {1}
    assert len(doc.page_cards.realized) == realized
    assert doc.page_cards[40].checkbox.isChecked()
