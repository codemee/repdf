"""Exercise real Windows non-client geometry rather than the offscreen plugin."""
import os
import subprocess
import sys

import pytest


@pytest.mark.parametrize('kind', ['minimize', 'maximize'])
@pytest.mark.parametrize('background', ['#f5f6f9', '#2b2142'])
def test_caption_hover_has_visible_background_and_clears_on_leave(qtbot, kind, background):
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QColor, QPalette
    from PySide6.QtWidgets import QWidget
    from repdf.window_chrome import CaptionButton

    window = QWidget()
    qtbot.addWidget(window)
    palette = window.palette()
    palette.setColor(QPalette.ColorRole.Window, QColor(background))
    window.setPalette(palette)
    window.setStyleSheet('QToolButton { background: transparent; border: none; }')
    window.resize(200, 100)
    button = CaptionButton(kind, window)
    button.move(20, 20)
    window.show()
    qtbot.mouseMove(window, QPoint(150, 70))
    rest = button.grab().toImage().pixelColor(5, 20)
    assert rest == QColor(background)
    qtbot.mouseMove(button, QPoint(20, 20))
    hovered = button.grab().toImage().pixelColor(5, 20)
    assert abs(hovered.lightness() - rest.lightness()) >= 15
    qtbot.mouseMove(window, QPoint(150, 70))
    assert button.grab().toImage().pixelColor(5, 20) == rest


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows native frame')
def test_native_titlebar_and_hit_testing():
    code = r'''
import ctypes as c
from ctypes import wintypes as w
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QCursor, QIcon
from PySide6.QtWidgets import QApplication, QMainWindow
from repdf.toolbar import OverflowToolBar
from repdf.window_chrome import WindowsChrome

class Window(QMainWindow):
    _closing = False
    def nativeEvent(self, kind, address):
        chrome = getattr(self, 'chrome', None)
        result = chrome.native_event(kind, address) if chrome else None
        return (True, result) if result is not None else super().nativeEvent(kind, address)

app = QApplication([])
window = Window()
window.setWindowIcon(QIcon('src/repdf/assets/repdf.png'))
window.toolbar = OverflowToolBar('Tools', window)
window.toolbar.setMovable(False)
window.toolbar.setFixedHeight(42)
action = window.toolbar.addAction('Open')
window.addToolBar(window.toolbar)
window.chrome = WindowsChrome(window)
assert window.chrome.api is not None
window.resize(640, 400)
window.show()
app.processEvents()
chrome = window.chrome
hwnd = int(window.winId())
send = chrome.api.SendMessageW
send.argtypes = [w.HWND, w.UINT, c.c_size_t, c.c_ssize_t]
send.restype = c.c_ssize_t
client_to_screen = chrome.api.ClientToScreen
client_to_screen.argtypes = [w.HWND, c.POINTER(w.POINT)]

def hit(widget, point=None):
    point = widget.rect().center() if point is None else point
    local = widget.mapTo(window, point)
    scale = window.devicePixelRatioF()
    native = w.POINT(round(local.x() * scale), round(local.y() * scale))
    client_to_screen(hwnd, c.byref(native))
    return send(hwnd, 0x84, 0, (native.x & 0xffff) | ((native.y & 0xffff) << 16))

assert hit(chrome.max_button) == 9
assert chrome.app_icon.width() == 34
assert chrome.app_icon.height() == window.toolbar.height()
assert not chrome.app_icon.pixmap().isNull()
assert chrome.app_icon.pixmap().deviceIndependentSize().width() == 24
assert chrome.app_icon.height() - chrome.app_icon.pixmap().deviceIndependentSize().height() >= 18
assert hit(chrome.app_icon) == 3
assert [button.glyph for button in chrome.buttons] == ['\ue921', '\ue922', '\ue8bb']
assert all(button.caption_font.family().startswith('Segoe ') for button in chrome.buttons)
assert hit(window.toolbar.widgetForAction(action)) == 1, (hit(window.toolbar.widgetForAction(action)), window.toolbar.geometry(), window.toolbar.widgetForAction(action).geometry(), window.devicePixelRatioF())
assert hit(window.toolbar, QPoint(window.toolbar.width() - 10, 20)) == 2
assert hit(window, QPoint(320, 200)) == 1
assert hit(window, QPoint(0, 0)) == 13
# The client begins at the frame top: no native caption-height gap.
outer = w.RECT()
chrome.api.GetWindowRect(hwnd, c.byref(outer))
origin = w.POINT(0, 0)
client_to_screen(hwnd, c.byref(origin))
assert origin.y == outer.top
# Maximize receives non-client mouse messages, bypassing Qt enter/leave.
rest = chrome.max_button.grab().toImage().pixelColor(5, 20)
send(hwnd, 0xa0, 9, 0)
hovered = chrome.max_button.grab().toImage().pixelColor(5, 20)
assert abs(hovered.lightness() - rest.lightness()) >= 15
original_cursor_pos = QCursor.pos
QCursor.pos = lambda: window.mapToGlobal(QPoint(320, 200))
chrome._check_hover()
assert chrome.max_button.grab().toImage().pixelColor(5, 20) == rest
assert not chrome.hover_timer.isActive()
QCursor.pos = original_cursor_pos
send(hwnd, 0xa1, 9, 0)
send(hwnd, 0xa2, 9, 0)
app.processEvents()
assert window.isMaximized()
assert chrome.max_button.glyph == '\ue923'
assert hit(chrome.max_button) == 9
chrome.toggle_maximized()
app.processEvents()
assert not window.isMaximized()
window.resize(320, 240)
app.processEvents()
assert all(button.isVisible() for button in chrome.buttons)
assert chrome.buttons[-1].geometry().right() < window.width()
chrome.buttons[0].click()
app.processEvents()
assert window.isMinimized()
window.showNormal()
chrome.buttons[-1].click()
assert not window.isVisible()
'''
    result = subprocess.run([sys.executable, '-c', code],
                            env={**os.environ, 'QT_QPA_PLATFORM': 'windows'},
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
