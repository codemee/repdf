"""Extend the main toolbar into macOS's native title bar.

An empty unifiedCompact NSToolbar lets AppKit position the traffic lights;
their frames must never be moved manually. No PyObjC dependency is needed.
"""
import ctypes as c
import sys

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QHBoxLayout, QWidget


# NSWindowToolbarStyleUnifiedCompact, from AppKit/NSWindow.h.
_UNIFIED_COMPACT = 4


class _AppKit:
    def __init__(self):
        self.lib = c.CDLL('/usr/lib/libobjc.A.dylib')
        self.lib.objc_getClass.argtypes = [c.c_char_p]
        self.lib.objc_getClass.restype = c.c_void_p
        self.lib.sel_registerName.argtypes = [c.c_char_p]
        self.lib.sel_registerName.restype = c.c_void_p
        self._calls = {}

    def send(self, receiver, selector, *args, result=c.c_void_p, types=()):
        key = (result, types)
        if key not in self._calls:
            self._calls[key] = c.CFUNCTYPE(result, c.c_void_p, c.c_void_p, *types)(
                ('objc_msgSend', self.lib))
        return self._calls[key](receiver, self.lib.sel_registerName(selector.encode()), *args)

    def window(self, owner):
        return self.send(int(owner.winId()), 'window')  # QWidget's WId is an NSView.

    def configure(self, window):
        mask = self.send(window, 'styleMask', result=c.c_ulong)
        self.send(window, 'setStyleMask:', mask | (1 << 15), result=None, types=(c.c_ulong,))
        self.send(window, 'setTitlebarAppearsTransparent:', True, result=None, types=(c.c_bool,))
        self.send(window, 'setTitleVisibility:', 1, result=None, types=(c.c_long,))
        toolbar = self.send(self.lib.objc_getClass(b'NSToolbar'), 'new')
        try:
            self.send(toolbar, 'setShowsBaselineSeparator:', False, result=None, types=(c.c_bool,))
            self.send(window, 'setToolbar:', toolbar, result=None, types=(c.c_void_p,))
            self.send(window, 'setToolbarStyle:', _UNIFIED_COMPACT, result=None, types=(c.c_long,))
        finally:
            self.send(toolbar, 'release', result=None)

    def fullscreen(self, window):
        return bool(self.send(window, 'styleMask', result=c.c_ulong) & (1 << 14))


class WindowDragArea(QObject):
    """Start a native move only after a press becomes an actual drag.

    Starting the system move on press would swallow the release of a plain
    click and leave toolbar hover states stuck.
    """

    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.press_position = None

    def eventFilter(self, watched, event):
        kind = event.type()
        left = Qt.MouseButton.LeftButton
        if kind == QEvent.Type.MouseButtonDblClick and event.button() == left:
            self.press_position = None
            self.owner.showNormal() if self.owner.isMaximized() else self.owner.showMaximized()
            return True
        if kind == QEvent.Type.MouseButtonPress and event.button() == left:
            self.press_position = event.globalPosition().toPoint()
            return True
        if kind == QEvent.Type.MouseMove and self.press_position is not None:
            if not event.buttons() & left:
                self.press_position = None
                return False
            distance = (event.globalPosition().toPoint() - self.press_position).manhattanLength()
            if distance >= QApplication.startDragDistance():
                self.press_position = None
                handle = self.owner.windowHandle()
                if handle is not None:
                    handle.startSystemMove()
            return True
        if kind == QEvent.Type.MouseButtonRelease and event.button() == left:
            pressed = self.press_position is not None
            self.press_position = None
            return pressed
        return False


class MacTitleBar(QObject):
    LEFT_INSET = 78
    RIGHT_INSET = 12  # Match the document workspace's outer margin.

    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.api = None
        if sys.platform != 'darwin' or QGuiApplication.platformName() != 'cocoa':
            return
        self.api = _AppKit()
        self._window = None
        # Qt 6.9+ also needs to know that the content covers the title bar.
        if hasattr(Qt.WindowType, 'ExpandedClientAreaHint'):
            owner.setWindowFlag(Qt.WindowType.ExpandedClientAreaHint)
            owner.setWindowFlag(Qt.WindowType.NoTitleBarBackgroundHint)
            owner.setAttribute(Qt.WidgetAttribute.WA_ContentsMarginsRespectsSafeArea, False)
        self.bar = QWidget(owner)
        self.bar.setObjectName('macTitleBar')
        self.bar.setFixedHeight(39)
        self.row = QHBoxLayout(self.bar)
        self.row.setSpacing(0)
        self.row.setContentsMargins(self.LEFT_INSET, 0, self.RIGHT_INSET, 1)
        owner.removeToolBar(owner.toolbar)
        owner.toolbar.setFixedHeight(38)
        # Qt's toolbar layout uses a single item margin for both axes. Keeping
        # horizontal padding at 4 also moves fixed-height groups down by 4.
        owner.toolbar.setStyleSheet('QToolBar { padding: 1px; }')
        owner.toolbar.enable_group_panel()
        self.row.addWidget(owner.toolbar, 1)
        owner.toolbar.show()
        # Keep settings outside the toolbar's overflow layout, as on Windows.
        if hasattr(owner, 'preferences_button'):
            for action, (menu, _) in owner.toolbar._menu_buttons.items():
                if menu is owner.preferences_menu:
                    owner.toolbar.removeAction(action)
                    break
            self.row.addWidget(owner.preferences_button)
            owner.preferences_button.show()
        owner.setMenuWidget(self.bar)
        owner.installEventFilter(self)
        self.drag_area = WindowDragArea(owner)
        owner.toolbar.installEventFilter(self.drag_area)
        self.bar.installEventFilter(self.drag_area)
        # Read the native style mask, including full screen entered via green.
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.sync)

    def sync(self):
        if not self.owner.isVisible():
            return
        window = self.api.window(self.owner)
        if not window:
            return
        if window != self._window:
            self.api.configure(window)
            self._window = window
        fullscreen = self.api.fullscreen(window)
        # In Tahoe's current design the empty native toolbar participates in
        # fullscreen auto-hide and can cover the Qt controls beneath it. It is
        # only needed to position traffic lights outside fullscreen.
        toolbar = self.api.send(window, 'toolbar')
        if toolbar and self.api.send(toolbar, 'isVisible', result=c.c_bool) == fullscreen:
            self.api.send(toolbar, 'setVisible:', not fullscreen, result=None, types=(c.c_bool,))
        inset = 0 if fullscreen else self.LEFT_INSET
        if self.row.contentsMargins().left() != inset:
            self.row.setContentsMargins(inset, 0, self.RIGHT_INSET, 1)

    def eventFilter(self, watched, event):
        kind = event.type()
        if watched is self.owner:
            if kind == QEvent.Type.Show:
                self.sync()
                self.timer.start()
            elif kind == QEvent.Type.Hide:
                self.timer.stop()
            elif kind in (QEvent.Type.WinIdChange, QEvent.Type.WindowStateChange):
                QTimer.singleShot(0, self.sync)
        return False
