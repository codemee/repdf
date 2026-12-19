"""Right-click menus for tabs, page cards and search results."""
from pathlib import Path
import subprocess
import sys

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox

from repdf.strings import localize_text, mnemonic as mn, tr


def reveal_in_file_manager(path):
    """Show ``path`` selected in the platform file manager."""
    path = Path(path)
    try:
        if sys.platform == 'win32':
            subprocess.Popen(['explorer', '/select,', str(path)])
        elif sys.platform == 'darwin':
            subprocess.Popen(['open', '-R', str(path)])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))
    except OSError:
        return False
    return True


def copy_path(path):
    QApplication.clipboard().setText(str(path))


def add_path_actions(menu, path):
    """Append the shared “copy path” and “show in folder” items."""
    menu.addAction(mn(tr('複製檔案路徑'), 'P'), lambda: copy_path(path))
    reveal = menu.addAction(mn(tr('在資料夾中顯示'), 'F'), lambda: reveal_in_file_manager(path))
    reveal.setEnabled(Path(path).exists())


def add_history_actions(menu, doc, *, enabled=True):
    """Undo/Redo for the document's annotation history, naming each operation.

    The history belongs to the whole document, not to the annotation under the
    pointer, so each item shows the operation it will undo or redo.
    """
    history = doc.annotation_store.undo
    for can, text, label, plain, key, run in (
            (history.canUndo(), history.undoText(), '復原「{name}」', '復原', 'U', history.undo),
            (history.canRedo(), history.redoText(), '重做「{name}」', '重做', 'R', history.redo)):
        title = tr(label, name=localize_text(text)) if can and text else tr(plain)
        menu.addAction(mn(title, key), run).setEnabled(enabled and can)


def show_tab_menu(pane, position):
    """Context menu for one document tab of ``pane``."""
    bar = pane.tabBar()
    index = bar.tabAt(position)
    if index < 0:
        return
    owner = pane.workspace.owner
    doc = pane.widget(index)
    if doc is None:
        return
    owner.workspace.activate(pane)
    idle = not owner._export_running
    documents = [pane.widget(i) for i in range(pane.count())]
    others = [d for d in documents if d is not doc]
    right = documents[index + 1:]

    def close_all(targets):
        for target in targets:
            owner.close_document(target)
            # A cancelled or asynchronous save leaves the tab open: stop there.
            if target.document_id in owner.documents:
                break

    def reload():
        if doc.modified:
            answer = QMessageBox.question(
                owner, tr('重新載入'),
                tr('「{name}」有尚未儲存的變更。重新載入會捨棄這些變更，是否繼續？', name=doc.source_path.name),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return
        owner._reload_document(doc)

    menu = QMenu(bar)
    menu.addAction(mn(tr('關閉'), 'C'), lambda: close_all([doc])).setEnabled(idle)
    menu.addAction(mn(tr('關閉其他標籤頁'), 'O'), lambda: close_all(others)).setEnabled(idle and bool(others))
    menu.addAction(mn(tr('關閉右側標籤頁'), 'R'), lambda: close_all(right)).setEnabled(idle and bool(right))
    menu.addSeparator()
    included = doc.include_checkbox.isChecked()
    menu.addAction(mn(tr('取消勾選此檔案'), 'E') if included else mn(tr('勾選此檔案'), 'I'),
                   doc.include_checkbox.click).setEnabled(doc.include_checkbox.isEnabled())
    menu.addAction(mn(tr('重新載入'), 'L'), reload).setEnabled(idle and doc.ready)
    menu.addSeparator()
    add_path_actions(menu, doc.source_path)
    menu.exec(bar.mapToGlobal(position))


def show_page_menu(doc, page_index, global_position):
    """Context menu for the page card showing original page ``page_index``."""
    owner = doc.owner
    if not doc.ready:
        return
    idle = not owner._export_running
    selected = page_index in doc.selected_pages
    everything = set(range(doc.page_count))
    order = doc.page_order
    movable = idle and not owner._selection_active()
    menu = QMenu(doc)

    def toggle():
        doc.set_selected_pages(doc.selected_pages ^ {page_index})

    def move(target):
        doc._move_page(page_index, target)

    menu.addAction(mn(tr('取消勾選此頁') if selected else tr('勾選此頁'), 'S'), toggle).setEnabled(idle)
    menu.addAction(mn(tr('只勾選此頁'), 'O'), lambda: doc.set_selected_pages({page_index})).setEnabled(idle)
    menu.addSeparator()
    menu.addAction(mn(tr('全選頁面'), 'A'), lambda: doc.set_selected_pages(everything)).setEnabled(
        idle and doc.selected_pages != everything)
    menu.addAction(mn(tr('取消全選'), 'C'), lambda: doc.set_selected_pages(set())).setEnabled(
        idle and bool(doc.selected_pages))
    menu.addAction(mn(tr('反向選取'), 'I'), lambda: doc.set_selected_pages(everything - doc.selected_pages)).setEnabled(idle)
    from repdf.page_selection import choose_page_range
    menu.addAction(mn(tr('指定頁碼…'), 'P'), lambda: choose_page_range(doc, doc.window())).setEnabled(idle)
    menu.addSeparator()
    position = order.index(page_index) if page_index in order else 0
    menu.addAction(mn(tr('移到最前面'), 'F'), lambda: move(order[0])).setEnabled(movable and position > 0)
    menu.addAction(mn(tr('移到最後面'), 'L'), lambda: move(order[-1])).setEnabled(movable and position < len(order) - 1)
    menu.addSeparator()
    add_history_actions(menu, doc, enabled=idle)
    menu.exec(global_position)
