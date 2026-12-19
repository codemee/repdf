import re

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication, QMenu
from pypdf import PdfWriter

from repdf import strings
from repdf.app import DocumentView, MainWindow
from repdf.context_menus import show_page_menu, show_tab_menu
from repdf.strings import localize_text, mnemonic, strip_mnemonic
from test_gui import ready_document


def access_keys(menu):
    keys = []
    for action in menu.actions():
        if action.isSeparator():
            continue
        found = re.search(r'(?<!&)&(\w)', action.text())
        assert found, f'missing access key: {action.text()!r}'
        keys.append(found.group(1).lower())
    return keys


@pytest.fixture
def capture_menus(monkeypatch):
    menus = []

    class RecordingMenu(QMenu):
        def exec(self, *args):
            menus.append(self)

    monkeypatch.setattr('repdf.context_menus.QMenu', RecordingMenu)
    return menus


def make_pdfs(tmp_path, names, pages=3):
    paths = []
    for name in names:
        writer = PdfWriter()
        for _ in range(pages):
            writer.add_blank_page(width=300, height=400)
        path = tmp_path / f'{name}.pdf'
        with path.open('wb') as stream:
            writer.write(stream)
        paths.append(path)
    return paths


def action(menu, key):
    return next(a for a in menu.actions() if f'&{key}' in a.text() or f'(&{key.upper()})' in a.text())


def test_mnemonic_adds_a_shared_access_key_in_both_languages(monkeypatch):
    monkeypatch.setattr(strings, 'LANGUAGE', 'zh')
    assert mnemonic('關閉', 'C') == '關閉(&C)'
    assert mnemonic('指定頁碼…', 'R') == '指定頁碼(&R)…'
    assert mnemonic('已有(&X)', 'C') == '已有(&X)'
    assert strip_mnemonic('指定頁碼(&R)…') == '指定頁碼…'
    monkeypatch.setattr(strings, 'LANGUAGE', 'en')
    assert mnemonic('Close tabs to the right', 'R') == 'Close tabs to the &right'
    assert mnemonic('Close other tabs', 'O') == 'Close &other tabs'
    assert mnemonic('Reload', 'L') == 'Re&load'
    assert mnemonic('Current tab’s folder and subfolders', 'S') == 'Current tab’s folder and &subfolders'
    assert mnemonic('Print', 'Z') == 'Print (&Z)'
    assert strip_mnemonic('Close tabs to the &right') == 'Close tabs to the right'
    assert strip_mnemonic('Fish && &Chips') == 'Fish & Chips'


def test_localize_text_keeps_the_access_key_when_the_language_changes(monkeypatch):
    monkeypatch.setattr(strings, 'LANGUAGE', 'en')
    assert localize_text('複製檔案路徑(&P)') == 'Copy file &path'
    monkeypatch.setattr(strings, 'LANGUAGE', 'zh')
    assert localize_text('Copy file &path') == '複製檔案路徑(&P)'
    # Recent files and other literal text with ``&`` are untouched.
    assert localize_text('&1  report.pdf') == '&1  report.pdf'
    assert localize_text('R&&D.pdf') == 'R&&D.pdf'


@pytest.mark.parametrize('language', ['zh', 'en'])
def test_tab_menu_closes_neighbours_and_has_unique_access_keys(qtbot, monkeypatch, tmp_path, capture_menus, language):
    monkeypatch.setattr(DocumentView, '_queue_all_renders', lambda self: None)
    monkeypatch.setattr(strings, 'LANGUAGE', language)
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    docs = [ready_document(window, path, 3) for path in make_pdfs(tmp_path, ['a', 'b', 'c', 'd'])]
    pane = window.tabs
    bar = pane.tabBar()
    show_tab_menu(pane, bar.tabRect(1).center())
    menu = capture_menus.pop()
    keys = access_keys(menu)
    assert len(keys) == len(set(keys))
    assert all(a.isEnabled() for a in menu.actions() if not a.isSeparator() and 'path' not in a.text().lower())
    action(menu, 'r').trigger()  # close tabs to the right: c and d
    assert window.ordered_documents() == docs[:2]
    show_tab_menu(pane, bar.tabRect(1).center())
    menu = capture_menus.pop()
    assert not action(menu, 'r').isEnabled()
    action(menu, 'o').trigger()  # close other tabs
    assert window.ordered_documents() == [docs[1]]
    show_tab_menu(pane, bar.tabRect(0).center())
    assert not action(capture_menus.pop(), 'o').isEnabled()
    window.close()


def test_tab_menu_toggles_inclusion_and_copies_path(qtbot, monkeypatch, tmp_path, capture_menus):
    monkeypatch.setattr(DocumentView, '_queue_all_renders', lambda self: None)
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    doc = ready_document(window, make_pdfs(tmp_path, ['only'])[0], 2)
    show_tab_menu(window.tabs, window.tabs.tabBar().tabRect(0).center())
    action(capture_menus.pop(), 'i').trigger()
    assert doc.include_checkbox.isChecked()
    show_tab_menu(window.tabs, window.tabs.tabBar().tabRect(0).center())
    menu = capture_menus.pop()
    assert 'Exclude' in strip_mnemonic(action(menu, 'e').text()) or '取消' in action(menu, 'e').text()
    action(menu, 'p').trigger()
    assert QApplication.clipboard().text() == str(doc.source_path)
    window.close()


@pytest.mark.parametrize('language', ['zh', 'en'])
def test_page_menu_selects_reorders_and_has_unique_access_keys(qtbot, monkeypatch, tmp_path, capture_menus, language):
    monkeypatch.setattr(DocumentView, '_queue_all_renders', lambda self: None)
    monkeypatch.setattr(strings, 'LANGUAGE', language)
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    doc = ready_document(window, make_pdfs(tmp_path, ['pages'], 4)[0], 4)
    card = doc.page_cards[2]
    card.context_requested.emit(2, QPoint())
    menu = capture_menus.pop()
    keys = access_keys(menu)
    assert len(keys) == len(set(keys))
    action(menu, 'o').trigger()  # select only this page
    assert doc.selected_pages == {2}
    assert [c.checkbox.isChecked() for c in doc.page_cards] == [False, False, True, False]
    show_page_menu(doc, 2, QPoint())
    menu = capture_menus.pop()
    action(menu, 'i').trigger()  # invert
    assert doc.selected_pages == {0, 1, 3}
    show_page_menu(doc, 2, QPoint())
    action(capture_menus.pop(), 'f').trigger()  # move to first
    assert doc.page_order[0] == 2
    show_page_menu(doc, 2, QPoint())
    menu = capture_menus.pop()
    assert not action(menu, 'f').isEnabled()
    action(menu, 'l').trigger()  # move to last
    assert doc.page_order[-1] == 2
    window._set_export_running(True)
    show_page_menu(doc, 0, QPoint())
    assert not any(a.isEnabled() for a in capture_menus.pop().actions() if not a.isSeparator())
    window._set_export_running(False)
    window.close()
