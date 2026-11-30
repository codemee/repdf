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


@pytest.mark.skipif(sys.platform != 'darwin', reason='macOS native title bar')
def test_mac_native_titlebar_and_fullscreen():
    code = r'''
import ctypes as c
import time
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMainWindow, QMenu, QToolButton, QWidgetAction
from repdf.mac_titlebar import MacTitleBar
from repdf.toolbar import OverflowToolBar

app = QApplication([])
window = QMainWindow()
window.toolbar = OverflowToolBar('Tools', window)
window.toolbar.setMovable(False)
window.addToolBar(window.toolbar)
action = window.toolbar.addAction('Open')
second = window.toolbar.addAction('Save')
window.toolbar.addSeparator()
third = window.toolbar.addAction('Search')
fourth = window.toolbar.addAction('Bookmarks')
for tool in (action, second, third, fourth):
    window.toolbar.widgetForAction(tool).setFixedSize(34, 34)
window.toolbar.addSeparator()
window.preferences_menu = QMenu('Settings', window)
window.preferences_menu.addAction('Theme')
window.preferences_button = window.toolbar.add_menu_button(
    window.preferences_menu, name='preferencesMenu', flatten_overflow=True)
window.toolbar.group_sections()
clicked = []
action.triggered.connect(lambda: clicked.append(True))
window.resize(640, 400)
window.chrome = chrome = MacTitleBar(window)
window.show()
QTest.qWait(100)
assert chrome.api is not None
assert chrome.bar.mapTo(window, QPoint()).y() == 0
assert chrome.bar.height() == 39
assert window.toolbar.height() == 38
assert window.toolbar.mapTo(window, QPoint()).x() == 78
api, native = chrome.api, chrome._window
assert api.send(native, 'styleMask', result=c.c_ulong) & (1 << 15)
assert api.send(native, 'titleVisibility', result=c.c_long) == 1
assert api.send(native, 'titlebarAppearsTransparent', result=c.c_bool)
assert api.send(native, 'toolbarStyle', result=c.c_long) == 4
assert api.send(native, 'toolbar')

class Point(c.Structure):
    _fields_ = [('x', c.c_double), ('y', c.c_double)]

def assert_traffic_lights_aligned():
    tool = window.toolbar.widgetForAction(action)
    toolbar_center = tool.mapTo(window, tool.rect().center()).y()
    for kind in range(3):
        button = api.send(native, 'standardWindowButton:', kind, types=(c.c_ulong,))
        assert button
        # Convert a point near the center of each native traffic light into
        # Qt's NSView coordinates. Checking toolbarStyle alone misses offsets.
        center = api.send(button, 'convertPoint:toView:', Point(7, 7), int(window.winId()),
                          result=Point, types=(Point, c.c_void_p))
        assert abs(center.y - toolbar_center) <= 1, (kind, center.y, toolbar_center)

assert_traffic_lights_aligned()
def assert_settings_pinned():
    button = window.preferences_button
    assert button.isVisible()
    assert button.menu() is window.preferences_menu
    assert button.mapTo(window, QPoint()).x() + button.width() == window.width() - 12
    assert button.mapTo(window, button.rect().center()).y() == 18

assert_settings_pinned()
QTest.mouseClick(window.toolbar.widgetForAction(action), Qt.MouseButton.LeftButton)
assert clicked == [True]
window.setWindowTitle('A different PDF')
window.resize(800, 500)
QTest.qWait(100)
assert window.toolbar.mapTo(window, QPoint()).x() == 78
assert api.send(native, 'toolbarStyle', result=c.c_long) == 4
assert_traffic_lights_aligned()

window.resize(160, 400)
QTest.qWait(100)
assert window.toolbar.overflow_button.isVisible()
assert_settings_pinned()
assert window.toolbar.overflow_button.mapTo(window, QPoint()).x() < window.preferences_button.x()
assert window.toolbar._group_panel
assert not window.toolbar.widgetForAction(action).isVisible()
window.toolbar._populate_overflow()
rows = [item.defaultWidget() for item in window.toolbar.overflow_menu.actions()
        if isinstance(item, QWidgetAction)]
assert len(rows) == 2
assert [[button.defaultAction() for button in row.findChildren(QToolButton)
         if button.defaultAction() is not None] for row in rows] == [[action, second], [third, fourth]]
window.resize(800, 500)
QTest.qWait(100)
assert not window.toolbar.overflow_button.isVisible()
assert all(window.toolbar.widgetForAction(tool).isVisible()
           for tool in (action, second, third, fourth))
assert_traffic_lights_aligned()
assert_settings_pinned()

def wait_for_inset(inset):
    deadline = time.monotonic() + 6
    while time.monotonic() < deadline:
        QTest.qWait(50)
        if chrome.row.contentsMargins().left() == inset:
            return
    raise AssertionError((inset, chrome.row.contentsMargins().left()))

# Use AppKit's action, just like clicking the green button, rather than relying
# on Qt's full-screen flag. Let each native animation finish before toggling.
api.send(native, 'toggleFullScreen:', None, result=None, types=(c.c_void_p,))
wait_for_inset(0)
QTest.qWait(1500)
assert not api.send(api.send(native, 'toolbar'), 'isVisible', result=c.c_bool)
api.send(native, 'toggleFullScreen:', None, result=None, types=(c.c_void_p,))
wait_for_inset(78)
QTest.qWait(1500)
assert_traffic_lights_aligned()
assert_settings_pinned()
assert api.send(api.send(native, 'toolbar'), 'isVisible', result=c.c_bool)
window.close()
assert not chrome.timer.isActive()
'''
    result = subprocess.run([sys.executable, '-c', code],
                            env={**os.environ, 'QT_QPA_PLATFORM': 'cocoa'},
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
