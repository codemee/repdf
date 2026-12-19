from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtWidgets import QApplication, QMenu

from repdf.annotation_graphics import transform
from test_annotation_editing import models, source_pdf
from test_navigation import load_window


def test_right_click_on_annotation_offers_edit_copy_delete(qtbot, tmp_path, monkeypatch):
    seen = []

    class RecordingMenu(QMenu):
        def exec(self, *args):
            seen.append(self)
            return next(a for a in self.actions() if '&D' in a.text() or '(&D)' in a.text())

    monkeypatch.setattr('repdf.annotation_editor.QMenu', RecordingMenu)
    source = tmp_path / 'menu.pdf'
    source_pdf(source)
    window, doc = load_window(qtbot, source)
    editor = window.annotation_editor
    model = models()[-1]
    editor.commit(doc, model, 'Callout')
    label = doc.page_cards[0].preview
    tx = transform(model['geometry'], label.width(), label.height())
    l, b, r, t = model['rect']
    center = tx.map(QPointF((l + r) / 2, (b + t) / 2)).toPoint()
    event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, center, label.mapToGlobal(center))
    QApplication.sendEvent(label, event)
    assert seen, 'annotation menu was not shown'
    assert not doc.annotation_store.items


def test_right_click_on_view_only_annotation_offers_copy_and_show(qtbot, tmp_path, monkeypatch):
    seen = []

    class RecordingMenu(QMenu):
        def exec(self, *args):
            seen.append([a.text() for a in self.actions()])
            return self.actions()[0]

    monkeypatch.setattr('repdf.annotation_editor.QMenu', RecordingMenu)
    page_menus = []

    class PageMenu(QMenu):
        def exec(self, *args):
            page_menus.append(self)

    monkeypatch.setattr('repdf.context_menus.QMenu', PageMenu)
    source = tmp_path / 'readonly.pdf'
    source_pdf(source)
    window, doc = load_window(qtbot, source)
    shown = []
    monkeypatch.setattr(window.navigation, 'activate', lambda document, destination: shown.append(destination))
    label = doc.page_cards[0].preview
    destination = {'page': 0, 'annotation_index': 3, 'contents': 'hello'}
    label.set_annotations([{'rect': (0.2, 0.2, 0.4, 0.4), 'destination': destination}])
    inside = label.rect().center() * 0.6
    QApplication.sendEvent(label, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, inside, label.mapToGlobal(inside)))
    assert seen == [['在註解窗格中顯示(&S)', '複製註解文字(&C)', '', '復原(&U)', '重做(&R)']]
    assert shown == [destination]
    outside = label.rect().bottomRight() - label.rect().center() * 0.1
    QApplication.sendEvent(label, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, outside, label.mapToGlobal(outside)))
    assert len(seen) == 1 and len(page_menus) == 1  # outside: the page menu instead


def test_right_click_on_sticky_note_with_real_mouse_sequence(qtbot, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QDialog, QPlainTextEdit

    seen = []

    class RecordingMenu(QMenu):
        def exec(self, *args):
            seen.append([a.text() for a in self.actions()])

    monkeypatch.setattr('repdf.annotation_editor.QMenu', RecordingMenu)
    monkeypatch.setattr(QDialog, 'exec', lambda dialog: (
        dialog.findChild(QPlainTextEdit).setPlainText('note'), QDialog.DialogCode.Accepted)[1])
    source = tmp_path / 'note.pdf'
    source_pdf(source)
    window, doc = load_window(qtbot, source)
    editor = window.annotation_editor
    label = doc.page_cards[0].preview
    tx = transform(doc.annotation_store.geometries[0], label.width(), label.height())
    editor.change_style(True, 'kind', 'note')
    editor.callout_action.trigger()
    qtbot.mouseClick(label, Qt.MouseButton.LeftButton, pos=tx.map(QPointF(100, 300)).toPoint())
    note = editor.current()
    editor.callout_action.setChecked(False)
    l, b, r, t = note['rect']
    center = tx.map(QPointF((l + r) / 2, (b + t) / 2)).toPoint()
    qtbot.mouseClick(label, Qt.MouseButton.RightButton, pos=center)
    QApplication.sendEvent(label, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, center, label.mapToGlobal(center)))
    assert seen and len([t for t in seen[0] if t]) == 5  # edit, copy, delete, undo, redo


def test_undo_and_redo_from_menus_name_the_operation(qtbot, tmp_path, monkeypatch):
    from repdf.context_menus import show_page_menu

    chosen = []
    shown = []

    class AnnotationMenu(QMenu):
        def exec(self, *args):
            shown.append([(a.text(), a.isEnabled()) for a in self.actions() if not a.isSeparator()])
            action = next(a for a in self.actions() if '(&U)' in a.text())
            action.trigger()  # QMenu.exec does this itself for the chosen item
            return action

    class PageMenu(QMenu):
        def exec(self, *args):
            chosen.append({a.text(): a for a in self.actions() if not a.isSeparator()})

    monkeypatch.setattr('repdf.annotation_editor.QMenu', AnnotationMenu)
    monkeypatch.setattr('repdf.context_menus.QMenu', PageMenu)
    source = tmp_path / 'undo.pdf'
    source_pdf(source)
    window, doc = load_window(qtbot, source)
    editor = window.annotation_editor
    model = models()[-1]
    editor.commit(doc, model, '新增文字註解')
    label = doc.page_cards[0].preview
    tx = transform(model['geometry'], label.width(), label.height())
    l, b, r, t = model['rect']
    center = tx.map(QPointF((l + r) / 2, (b + t) / 2)).toPoint()
    QApplication.sendEvent(label, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, center, label.mapToGlobal(center)))
    undo_text, undo_enabled = shown[0][-2]
    assert undo_enabled and undo_text == '復原「新增文字註解」(&U)'
    assert shown[0][-1] == ('重做(&R)', False)
    assert not doc.annotation_store.items  # the menu chose Undo

    show_page_menu(doc, 0, QPoint())
    entries = chosen.pop()
    assert entries['重做「新增文字註解」(&R)'].isEnabled() and not entries['復原(&U)'].isEnabled()
    entries['重做「新增文字註解」(&R)'].trigger()
    assert len(doc.annotation_store.items) == 1
