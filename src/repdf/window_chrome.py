"""Windows toolbar title bar with native resize borders and Snap Layouts."""
import ctypes as c
import sys
from ctypes import wintypes as w

from PySide6.QtCore import QEvent, QObject, QPoint, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QPainter, QPalette
from PySide6.QtWidgets import QHBoxLayout, QLabel, QToolButton, QWidget

from repdf.strings import tr


class CaptionButton(QToolButton):
    """Use Microsoft's caption glyphs, independent of Qt's Fusion tool icons."""

    def __init__(self, kind, parent):
        super().__init__(parent)
        self.kind = kind
        self._hovered = False
        self.glyph = {'minimize': '\ue921', 'maximize': '\ue922', 'close': '\ue8bb'}[kind]
        family = 'Segoe Fluent Icons' if 'Segoe Fluent Icons' in QFontDatabase.families() else 'Segoe MDL2 Assets'
        self.caption_font = QFont(family)
        self.caption_font.setPixelSize(10)
        self.setFixedSize(46, 42)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def set_hovered(self, hovered):
        if self._hovered != hovered:
            self._hovered = hovered
            self.update()

    def enterEvent(self, event):
        super().enterEvent(event)
        self.set_hovered(True)

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.set_hovered(False)

    def paintEvent(self, event):
        painter = QPainter(self)
        # QToolButton's transparent stylesheet replaces its Window color with
        # transparent black. Use the actual window palette to choose the theme
        # and paint an opaque, visible caption background.
        palette = self.window().palette()
        group = QPalette.ColorGroup.Active if self.window().isActiveWindow() else QPalette.ColorGroup.Inactive
        foreground = palette.color(group, QPalette.ColorRole.WindowText)
        painter.fillRect(self.rect(), palette.color(QPalette.ColorRole.Window))
        hovered = self._hovered or self.isDown()
        if hovered:
            if self.kind == 'close':
                painter.fillRect(self.rect(), QColor('#c50f1f' if self.isDown() else '#c42b1c'))
                foreground = QColor('white')
            else:
                dark = palette.color(QPalette.ColorRole.Window).lightness() < 128
                painter.fillRect(self.rect(), QColor(255, 255, 255, 38 if self.isDown() else 26)
                                 if dark else QColor(0, 0, 0, 32 if self.isDown() else 20))
        painter.setPen(foreground)
        painter.setFont(self.caption_font)
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.glyph)


class WindowsChrome(QObject):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.api = None
        self._max_pressed = False
        if sys.platform != 'win32' or QGuiApplication.platformName() != 'windows':
            return
        self.api = c.WinDLL('user32', use_last_error=True)
        signatures = {
            'DefWindowProcW': ([w.HWND, w.UINT, c.c_size_t, c.c_ssize_t], c.c_ssize_t),
            'SetWindowPos': ([w.HWND, w.HWND, c.c_int, c.c_int, c.c_int, c.c_int, w.UINT], w.BOOL),
            'GetWindowRect': ([w.HWND, c.POINTER(w.RECT)], w.BOOL),
            'GetDpiForWindow': ([w.HWND], w.UINT),
            'GetSystemMetricsForDpi': ([c.c_int, w.UINT], c.c_int),
            'IsZoomed': ([w.HWND], w.BOOL),
            'ScreenToClient': ([w.HWND, c.POINTER(w.POINT)], w.BOOL),
        }
        for name, (args, result) in signatures.items():
            function = getattr(self.api, name)
            function.argtypes, function.restype = args, result

        # A separate fixed area keeps caption controls out of toolbar overflow.
        self.bar = QWidget(owner)
        self.bar.setObjectName('windowTitleBar')
        row = QHBoxLayout(self.bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.app_icon = QLabel(self.bar)
        self.app_icon.setObjectName('titleBarAppIcon')
        self.app_icon.setFixedSize(34, 42)
        self.app_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.app_icon.setAccessibleName('RePDF')
        self.app_icon.setPixmap(owner.windowIcon().pixmap(QSize(24, 24), owner.devicePixelRatioF()))
        row.addWidget(self.app_icon)
        owner.removeToolBar(owner.toolbar)
        row.addWidget(owner.toolbar, 1)
        owner.toolbar.show()
        if hasattr(owner.toolbar, 'enable_group_panel'):
            owner.toolbar.enable_group_panel()
        if hasattr(owner, 'preferences_button'):
            for action, (menu, _) in owner.toolbar._menu_buttons.items():
                if menu is owner.preferences_menu:
                    owner.toolbar.removeAction(action)
                    break
            row.addWidget(owner.preferences_button)
            owner.preferences_button.show()
        self.buttons = []
        for name, callback in (('minimize', owner.showMinimized),
                               ('maximize', self.toggle_maximized), ('close', owner.close)):
            button = CaptionButton(name, self.bar)
            button.setObjectName(f'window{name.title()}Button')
            button.clicked.connect(callback)
            row.addWidget(button)
            self.buttons.append(button)
        self.max_button = self.buttons[1]
        owner.setMenuWidget(self.bar)
        owner.installEventFilter(self)
        self.hover_timer = QTimer(self)
        self.hover_timer.setInterval(60)
        self.hover_timer.timeout.connect(self._check_hover)
        self.refresh_buttons()

    def refresh_buttons(self):
        if self.api is None:
            return
        maximized = self.owner.isMaximized()
        for button, glyph, label in zip(self.buttons, (
                '\ue921', '\ue923' if maximized else '\ue922', '\ue8bb'),
                (tr('最小化'), tr('還原') if maximized else tr('最大化'), tr('關閉'))):
            button.glyph = glyph
            button.update()
            button.setAccessibleName(label)
            # Windows handles hovering over the maximize button.
            button.setToolTip('' if button is self.max_button else label)

    def toggle_maximized(self):
        self.owner.showNormal() if self.owner.isMaximized() else self.owner.showMaximized()

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Type.WindowStateChange, QEvent.Type.PaletteChange, QEvent.Type.ActivationChange):
            self.refresh_buttons()
        if event.type() in (QEvent.Type.Show, QEvent.Type.WinIdChange):
            QTimer.singleShot(0, self.refresh_frame)
        return False

    def refresh_frame(self):
        if not self.owner.isVisible() or self.owner._closing:
            return
        self.api.SetWindowPos(int(self.owner.winId()), None, 0, 0, 0, 0, 0x0037)

    def _check_hover(self):
        from PySide6.QtGui import QCursor
        hovered = self.max_button.rect().contains(self.max_button.mapFromGlobal(QCursor.pos()))
        self.max_button.set_hovered(hovered)
        if not hovered:
            self._max_pressed = False
            self.max_button.setDown(False)
            self.hover_timer.stop()

    def native_event(self, event_type, address):
        if self.api is None or bytes(event_type) not in (b'windows_generic_MSG', b'windows_dispatcher_MSG'):
            return None
        msg = c.cast(int(address), c.POINTER(w.MSG)).contents
        hwnd, message = msg.hWnd, msg.message
        if message == 0x0083:  # WM_NCCALCSIZE: preserve native left/right/bottom borders.
            if not msg.wParam:
                return 0
            rect = c.cast(msg.lParam, c.POINTER(w.RECT)).contents
            top = rect.top
            self.api.DefWindowProcW(hwnd, message, msg.wParam, msg.lParam)
            if self.api.IsZoomed(hwnd):
                dpi = self.api.GetDpiForWindow(hwnd)
                top += (self.api.GetSystemMetricsForDpi(33, dpi)
                        + self.api.GetSystemMetricsForDpi(92, dpi))
            rect.top = top
            return 0
        if message == 0x0084:  # WM_NCHITTEST; screen coordinates can be negative.
            x = c.c_short(msg.lParam & 0xffff).value
            y = c.c_short((msg.lParam >> 16) & 0xffff).value
            rect = w.RECT()
            self.api.GetWindowRect(hwnd, c.byref(rect))
            if not self.api.IsZoomed(hwnd):
                edge = max(1, round(6 * self.api.GetDpiForWindow(hwnd) / 96))
                corner = edge * 2
                left, right = x < rect.left + edge, x >= rect.right - edge
                top, bottom = y < rect.top + edge, y >= rect.bottom - edge
                if (top and x < rect.left + corner) or (left and y < rect.top + corner):
                    return 13  # HTTOPLEFT
                if (top and x >= rect.right - corner) or (right and y < rect.top + corner):
                    return 14
                if (bottom and x < rect.left + corner) or (left and y >= rect.bottom - corner):
                    return 16
                if (bottom and x >= rect.right - corner) or (right and y >= rect.bottom - corner):
                    return 17
                for hit, active in ((10, left), (11, right), (12, top), (15, bottom)):
                    if active:
                        return hit
            point = w.POINT(x, y)
            self.api.ScreenToClient(hwnd, c.byref(point))
            scale = self.owner.devicePixelRatioF()
            position = QPoint(round(point.x / scale), round(point.y / scale))
            if self.max_button.rect().contains(self.max_button.mapFrom(self.owner, position)):
                return 9  # HTMAXBUTTON enables Windows 11 Snap Layouts.
            if self.app_icon.rect().contains(self.app_icon.mapFrom(self.owner, position)):
                return 3  # HTSYSMENU: the usual application-icon system menu.
            child = self.owner.childAt(position)
            if child in (self.bar, self.owner.toolbar) or (
                    child is not None and child.parent() is self.owner.toolbar
                    and type(child) is QWidget and not child.actions()):
                return 2  # HTCAPTION: native drag, double click, system menu.
            return 1  # HTCLIENT: never hit the hidden native caption buttons.
        if message == 0x00A0 and msg.wParam == 9:  # WM_NCMOUSEMOVE
            self.max_button.set_hovered(True)
            self.hover_timer.start()
            return self.api.DefWindowProcW(hwnd, message, msg.wParam, msg.lParam)
        if message in (0x00A1, 0x00A3) and msg.wParam == 9:  # DOWN / DBLCLK
            self._max_pressed = True
            self.max_button.setDown(True)
            return 0
        if message == 0x00A2 and msg.wParam == 9:  # WM_NCLBUTTONUP
            pressed, self._max_pressed = self._max_pressed, False
            self.max_button.setDown(False)
            if pressed:
                QTimer.singleShot(0, self.toggle_maximized)
            return 0
        return None
