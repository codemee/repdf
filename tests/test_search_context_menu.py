from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QFocusEvent
from PySide6.QtWidgets import QApplication, QComboBox, QMenu, QMessageBox, QWidget

from repdf.combo_popup import popup_on_shortcut
from repdf.message_dialogs import unsaved_changes_message
from test_navigation import load_window
from test_search import search_pdf, wait_search


def record_menus(monkeypatch):
    menus = []

    class RecordingMenu(QMenu):
        def exec(self, *args):
            menus.append(self)

    monkeypatch.setattr('repdf.search_panel.QMenu', RecordingMenu)
    return menus


def test_result_menus_only_offer_non_navigating_actions(qtbot, tmp_path, monkeypatch):
    menus = record_menus(monkeypatch)
    first, second = tmp_path / 'a.pdf', tmp_path / 'b.pdf'
    for source in (first, second):
        search_pdf(source, [[(40, 300, 'target')]])
    window, _doc = load_window(qtbot, first)
    controller = window.search_controller
    controller.open()
    controller.panel.scope.setCurrentIndex(3)
    controller.panel.query.setText('target')
    controller.start()
    wait_search(qtbot, controller)
    files = controller.panel.files
    assert files.topLevelItemCount() == 2
    controller._result_menu(files, controller._file_menu, files.visualItemRect(files.topLevelItem(0)).center())
    texts = [a.text() for a in menus.pop().actions() if not a.isSeparator()]
    assert len(texts) == 4 and any('(&E)' in t for t in texts)
    assert not any('切換' in t or '跳至' in t for t in texts)
    paragraphs = controller.panel.paragraphs
    controller._result_menu(paragraphs, controller._paragraph_menu,
                            paragraphs.visualItemRect(paragraphs.topLevelItem(0)).center())
    assert [a.text() for a in menus.pop().actions()] == ['複製命中段落(&C)']


def test_exclude_file_drops_it_and_ignores_late_results(qtbot, tmp_path, monkeypatch):
    first, second = tmp_path / 'a.pdf', tmp_path / 'b.pdf'
    for source in (first, second):
        search_pdf(source, [[(40, 300, 'target')]])
    window, _doc = load_window(qtbot, first)
    controller = window.search_controller
    controller.open()
    controller.panel.scope.setCurrentIndex(3)
    controller.panel.query.setText('target')
    controller.start()
    wait_search(qtbot, controller)
    files = controller.panel.files
    names = [files.topLevelItem(i).text(0) for i in range(files.topLevelItemCount())]
    assert names == ['a.pdf', 'b.pdf']
    excluded = files.topLevelItem(0).data(0, Qt.ItemDataRole.UserRole)
    controller._exclude_file(excluded)
    assert [files.topLevelItem(i).text(0) for i in range(files.topLevelItemCount())] == ['b.pdf']
    assert excluded not in controller.targets and excluded not in controller.results
    assert controller.panel.paragraphs.topLevelItemCount() == 1
    assert '1 個段落' in controller.panel.status.text()
    controller._exclude_file(excluded)  # already gone
    controller._exclude_file(files.topLevelItem(0).data(0, Qt.ItemDataRole.UserRole))
    assert files.topLevelItemCount() == 0 and controller.panel.paragraphs.topLevelItemCount() == 0


def test_access_key_focus_opens_the_combo_list_but_mouse_focus_does_not(qtbot, monkeypatch):
    host = QWidget()
    qtbot.addWidget(host)
    combo = QComboBox(host)
    combo.addItems(['a', 'b'])
    opened = []
    monkeypatch.setattr(combo, 'showPopup', lambda: opened.append(True))
    popup_on_shortcut(combo)
    host.show()
    qtbot.waitExposed(host)
    combo.setFocus(Qt.FocusReason.MouseFocusReason)
    qtbot.wait(30)
    assert not opened
    combo.clearFocus()
    combo.setFocus(Qt.FocusReason.ShortcutFocusReason)
    qtbot.waitUntil(lambda: bool(opened), timeout=1000)


def test_unsaved_changes_buttons_have_access_keys(qtbot):
    message = unsaved_changes_message(None, 'a.pdf')
    texts = {kind: message.button(kind).text() for kind in (
        QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Discard, QMessageBox.StandardButton.Save)}
    assert list(texts.values()) == ['取消(&C)', '不儲存(&D)', '儲存(&S)']
