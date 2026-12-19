"""Open a combo box's list when its access key moves focus to it."""
from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from shiboken6 import isValid


class _PopupOnShortcut(QObject):
    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.FocusIn and event.reason() == Qt.FocusReason.ShortcutFocusReason:
            QTimer.singleShot(0, lambda: watched.showPopup() if isValid(watched) and watched.hasFocus() else None)
        return False


def popup_on_shortcut(*combos):
    """Make a label's access key expand each combo box instead of only focusing it."""
    for combo in combos:
        helper = _PopupOnShortcut(combo)
        combo.installEventFilter(helper)
