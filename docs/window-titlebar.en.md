# PySide6: Make the Toolbar Double as the Window Title Bar

[繁體中文](window-titlebar.md) | [English](window-titlebar.en.md)

[← README](../README.en.md) · [UI design reference](UI_DESIGN.en.md) · [Implementation and maintenance guide](IMPLEMENTATION.en.md)

This document describes the approach RePDF uses today, in a form other **PySide6 / Qt Widgets / QMainWindow** projects can port. The macOS concept follows FEditor's egui implementation, but Qt's layout, native events, and packaging differ, so egui's size settings cannot be copied directly.

Reference environment: macOS 26.5.2, Apple Silicon, PySide6 / Qt 6.11.2, Python 3.13.1, PyInstaller 6.22.3. Sizes are Qt logical pixels; on macOS they correspond to window-coordinate points, not Retina physical pixels. The Windows sections describe the existing implementation and its test entry points; they do not mean native Windows behavior was verified on this Mac.

## 1. Platform strategy

| Platform | Title bar integration | Window controls | Drag and resize |
| --- | --- | --- | --- |
| macOS / `cocoa` | Keep the system title bar, make it transparent, and extend Qt content into it | Native traffic-light buttons | Blank areas use Qt's system move; edge resizing and the green button stay with AppKit |
| Windows / `windows` | Reclaim the native title bar area; the Qt toolbar acts as the title bar | Custom minimize, maximize, and close buttons | Win32 non-client hit testing keeps border resizing, dragging, and Snap Layouts |
| Linux, `offscreen`, etc. | Neither controller integrates | Unchanged | Unchanged |

Each controller checks both `sys.platform` and `QGuiApplication.platformName()`, so a macOS offscreen test never treats a Qt test window pointer as an AppKit object.

## 2. Files to read when porting

| File | Responsibility and porting scope |
| --- | --- |
| [`mac_titlebar.py`](../src/repdf/mac_titlebar.py) | macOS native bridge, top container, full-screen sync, and dragging; the main source for a macOS port |
| [`window_chrome.py`](../src/repdf/window_chrome.py) | Windows title bar container, custom caption buttons, and native event handling |
| [`toolbar.py`](../src/repdf/toolbar.py) | Whole-group overflow, the `>>` panel, QAction and slider sync; not a built-in Qt feature |
| [`app.py`](../src/repdf/app.py) | `_build_toolbar()`, controller creation order, `nativeEvent()` forwarding |
| [`status_bar.py`](../src/repdf/status_bar.py) | Companion status bar side margins; portable on its own |
| [`repdf.spec`](../packaging/repdf.spec) | Preserve the original bootloader SDK, re-sign, and build the App bundle |
| [`build_desktop.py`](../scripts/build_desktop.py) | Final SDK, full signature, packaging, and DMG verification |
| [`test_window_chrome.py`](../tests/test_window_chrome.py), [`test_toolbar_group_panel.py`](../tests/test_toolbar_group_panel.py) | Native geometry, full screen, fixed settings button, and group panel tests |
| [`titlebar_smoke.py`](../src/repdf/titlebar_smoke.py) | Verify native window state inside the packaged process |

When porting, replace the `repdf.*` imports, translation function, icon source, application name, and settings entry point. You do not need to move any PDF, OCR, or reader features. Copied source must still comply with this project's [GPL-3.0-only license](../LICENSE).

## 3. Build the toolbar, then install the title bar controller

Create all tools, menus, and groups first, then the controllers, and show the window last. The controllers move the existing toolbar; do not create a second copy.

```python
# Assumes these three modules were moved into your project with imports adjusted.
from PySide6.QtWidgets import QMainWindow, QMenu
from myapp.toolbar import OverflowToolBar
from myapp.mac_titlebar import MacTitleBar
from myapp.window_chrome import WindowsChrome

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self._closing = False  # Checked by WindowsChrome.refresh_frame().
        self.toolbar = OverflowToolBar("Tools", self)
        self.toolbar.setMovable(False)
        self.toolbar.setFloatable(False)
        self.toolbar.setFixedHeight(42)
        self.addToolBar(self.toolbar)

        for name in ("Open", "Save"):
            action = self.toolbar.addAction(name)
            self.toolbar.widgetForAction(action).setFixedSize(34, 34)
        self.toolbar.addSeparator()  # Each separated section is one tool group.
        self.preferences_menu = QMenu("Settings", self)
        self.preferences_button = self.toolbar.add_menu_button(
            self.preferences_menu, name="preferencesMenu", flatten_overflow=True)
        self.toolbar.group_sections()

        self._windows_chrome = WindowsChrome(self)
        self._mac_titlebar = MacTitleBar(self)

    def nativeEvent(self, kind, message):
        chrome = getattr(self, "_windows_chrome", None)
        result = chrome.native_event(kind, message) if chrome else None
        if result is not None:
            return True, result
        return super().nativeEvent(kind, message)
```

The example only shows the wiring; connect real QActions to your own features, shortcuts, and unsaved-changes flow. Keep a Python reference to each controller. If you already have `nativeEvent()` logic, merge the forwarding order instead of overwriting other native handling. `setMenuWidget()` also occupies the top of the QMainWindow; if your project already has a custom menu widget, merge the layouts.

## 4. macOS: both Qt and AppKit settings are required

### Extend Qt content into the title bar

On Qt 6.9 or later, set first:

```python
owner.setWindowFlag(Qt.WindowType.ExpandedClientAreaHint)
owner.setWindowFlag(Qt.WindowType.NoTitleBarBackgroundHint)
owner.setAttribute(Qt.WidgetAttribute.WA_ContentsMarginsRespectsSafeArea, False)
```

Set these flags before showing the window. The last one lets the top container enter the title bar area instead of automatically avoiding the whole title bar. After porting, still check the content boundary on a notched display and in native full screen.

The code keeps a pre-6.9 branch behind `hasattr()`, but this guide was verified on Qt 6.11.2; supporting older Qt requires separate testing of native geometry and events.

### Get the native NSWindow

On the Qt Cocoa platform, `int(owner.winId())` is an **NSView pointer, not an NSWindow**. Send the Objective-C `window` message to get the NSWindow. Create, query, and modify these AppKit objects only on the Qt main thread.

The code bridges `libobjc` with the standard-library `ctypes` and does not depend on PyObjC. Copy the whole `_AppKit` class and keep the return and argument types of every `objc_msgSend` call, especially pointers, `NSInteger`, style masks, and BOOL; do not replace them with an untyped generic call.

The native window settings are below; see the source for the full calls:

| API | Current value | Purpose |
| --- | --- | --- |
| `setStyleMask:` | Original mask OR `1 << 15` | Add `FullSizeContentView` while keeping other window capabilities |
| `setTitlebarAppearsTransparent:` | `True` | Transparent title bar |
| `setTitleVisibility:` | `1` (hidden) | Do not draw the title text; the `setWindowTitle()` title is still kept |
| `NSToolbar.setShowsBaselineSeparator:` | `False` | No native toolbar bottom line |
| `setToolbar:` | An empty `NSToolbar` | Let AppKit lay out the native buttons |
| `setToolbarStyle:` | **`4` (unifiedCompact)** | Compact native title bar height |

`NSWindowToolbarStyle` is ordered `Automatic=0`, `Expanded=1`, `Preference=2`, `Unified=3`, `UnifiedCompact=4`. **`2` is not unifiedCompact**; using the wrong value once pushed the traffic lights to the bottom edge of the Qt toolbar. Name the values in one place and check them against the SDK's `AppKit/NSWindow.h`.

The `NSToolbar` exists only so the system lays out the traffic lights; the real tools are still drawn by Qt. After the native window retains the toolbar, release the Objective-C reference held at creation to avoid a leak. Install it once per NSWindow, and configure again when the native window pointer changes.

## 5. Align the traffic lights: adjust Qt, do not move native buttons

Current macOS layout:

| Item | Value |
| --- | --- |
| Top container height | 39 |
| QToolBar height | 38 |
| Container margins | left 78, top 0, right 12, bottom 1 |
| Full-screen container margins | left 0, top 0, right 12, bottom 1 |
| QToolBar QSS | `QToolBar { padding: 1px; }` |
| Regular tool button | 34 × 34, icon 20 × 20 |
| Percentage text button | 64 × 34 |
| Horizontal spacing within a group | 4 |

Use `owner.removeToolBar(owner.toolbar)` to take the toolbar out of QMainWindow's normal toolbar area, put it in the top container with `row.addWidget(owner.toolbar, 1)`, and finish with `owner.setMenuWidget(bar)`. The container has a fixed height of 39 so Qt does not squeeze it back to a normal title bar height.

Port these values as a set. Qt's toolbar uses a single item margin for both axes; reducing only the QSS vertical padding while leaving the horizontal padding at 4 still measured a 4-point layout inset here, pushing the fixed 34-point groups down. A uniform `padding: 1px` on all four sides removed the problem.

Tests should compare the **centers of the real tool buttons** with the centers of the three native buttons, not just the rectangle of the whole toolbar. The toolbar frame can line up while the fixed-height groups inside are still offset.

Do not set the frame of `standardWindowButton()` manually, and do not keep patching its coordinates. AppKit re-lays them out when the title changes, the window resizes, and on entering or leaving full screen. When size or alignment needs to change, first decide whether it is a Qt padding problem, a native style problem, or the SDK appearance compatibility mode.

## 6. Native full screen and blank-area dragging

### Sync from NSWindow state

Do not rely only on Qt's fullscreen flag. The native green button and system animation may update at a different time from Qt state; the code reads `NSWindow.styleMask & (1 << 14)` directly.

`MacTitleBar` starts a 100 ms QTimer on Show and stops it on Hide; `WinIdChange` and `WindowStateChange` each schedule one more sync. On a state change:

| State | Left reserve | Empty native NSToolbar | Real Qt toolbar |
| --- | --- | --- | --- |
| Normal window | 78 | Shown | Shown |
| Native full screen | 0 | Hidden | Shown |
| After exit | 78 | Shown again | Shown |

In macOS Tahoe's new appearance, the empty NSToolbar takes part in full-screen auto-hide and can cover the Qt toolbar below it. Hide it in full screen and show it again afterwards; do not hide the real Qt toolbar with it. During sync, change native visibility and container margins only when the state differs.

This is the main window's **macOS native full screen**, a different flow from RePDF's F11 / reading full-screen preview window.

### Drag only from blank areas

Install a `WindowDragArea` event filter on the top container and the QToolBar. A left press on a blank area only records the screen position; `owner.windowHandle().startSystemMove()` is called only after the mouse is held and moves past `QApplication.startDragDistance()`. Releasing the left button or a double-click clears the pending drag, and a double-click calls `showMaximized()` / `showNormal()`. Do not start the system move on press: a plain click would enter the native move flow and the toolbar hover state would be lost. Also do not intercept the same events on every tool button, or button clicks become drags.

The double-click currently always toggles maximize / restore and does not read the macOS "double-click a window's title bar" user preference; a project that must follow that preference needs extra handling.

## 7. The `>>` group panel and the fixed `...` settings button

The two buttons have different purposes:

- **`>>`**: appears only when the tools do not fit, sits right after the last group still shown (not fixed at the far right edge of the toolbar), and expands the hidden tool groups, one group per row.
- **`...`**: fixed at the far right of the top container, opens the settings menu; it never enters the group panel.

The group panel is a feature of RePDF's `OverflowToolBar`, shared by Windows and macOS:

1. Separators divide groups; a drop-down arrow belongs in the same group as its main button.
2. Call `group_sections()` after all tools are built, making each group one Qt overflow item.
3. Call **`enable_group_panel()`** when installing the title bar. If you only move the toolbar and skip this step, the original three-dot menu behavior remains.
4. Keep the zero-size first-item sentinel so the frontmost real group can overflow completely in a very narrow window instead of being covered by the extension button.
5. Panel buttons share the original QAction and QMenu; controls such as sliders get a synced proxy. Do not move the original control into the panel, or rebuilding or closing the panel breaks the toolbar.
6. QActions stay on the main window so shortcuts of hidden groups still work; when widened, the whole group returns to the toolbar.

The settings button can first be added to the toolbar; the controller then removes its QWidgetAction from the toolbar and puts the original button at the right end of the top QHBoxLayout and calls `show()`. The `_menu_buttons` used here is an internal data structure of `OverflowToolBar`, not a standard QToolBar API; a project that creates the settings button inside the top container from the start can skip the removal step.

The container keeps a 12 right margin so the settings button's right edge aligns with the content pane. Only separators and normal spacing sit between groups; there is no expanding spacer before the zoom percentage, so leftover space naturally falls between the tool groups and the fixed settings button.

## 8. Native handling to keep when porting to Windows

Windows uses a different controller. Do not apply the macOS NSWindow options there, and do not consider it done just by switching to `FramelessWindowHint`.

- `WM_NCCALCSIZE`: pass it to `DefWindowProcW` to keep the native left, right, and bottom borders, then reclaim the top caption area. When maximized, add back the top resize border so content is not clipped.
- `WM_NCHITTEST`: test corner and edge resizing first, then the caption buttons and the blank toolbar area. Keep the sign of screen coordinates and handle DPI when converting to Qt coordinates.
- The maximize button returns `HTMAXBUTTON`, and non-client mouse messages must be handled to keep Windows 11 Snap Layouts; Qt's `clicked` signal alone is not enough.
- The application icon returns `HTSYSMENU`, the blank drag area returns `HTCAPTION`, and interactive controls return `HTCLIENT`.
- Buttons use Segoe Fluent Icons, falling back to Segoe MDL2 Assets when missing; the maximize / restore glyph follows the window state. Non-client hover must also be synced; Qt enter / leave alone is not enough.
- Toolbar height is 42; the app icon area is 34 × 42 with a 24 × 24 icon; the three window controls are each 46 × 42. Settings and the caption buttons sit outside the overflow toolbar.
- `close` connects to the main window's existing `close()` to keep the unsaved-changes confirmation; do not exit the process directly.

For the full message order, corner codes, and DPI conversion, use [`WindowsChrome.native_event()`](../src/repdf/window_chrome.py); see section 3 for the main window wiring.

## 9. macOS buttons look smaller: check the final executable's SDK

Even though the system draws the traffic lights, they may use the old appearance. The Python used for the source tests was built with SDK 14.2, and macOS 26 showed the old buttons. Switching among `unifiedCompact` / `unified` / `expanded` did not change this difference.

uv-managed Python (python-build-standalone) is built with a fixed older SDK that does not follow the local SDK: in the PicView project, 3.13.1 measured 14.2, while 3.11.18, 3.12.16, 3.13.18, and 3.14.10 all measured 15.0. So running from source with `uv run` always shows the old small buttons regardless of Python version; check the packaged build to confirm. Homebrew's Python is built with the local SDK (3.15.2 measured 26.5).

Check the launching process, not just the Python or Qt package version:

```sh
xcrun vtool -show-build .venv/bin/python
xcrun vtool -show-build output/desktop/dist/RePDF.app/Contents/MacOS/repdf
```

In this build, PyInstaller's original bootloader already used SDK 26.2, but when creating the EXE PyInstaller deliberately sets the final executable's SDK back to Python's 14.2 for old Tk compatibility. **Rebuilding the bootloader or changing build machines does not guarantee the final SDK is kept.**

RePDF explicitly excludes Tk, so the `.spec` restores the SDK the bootloader actually used **after EXE and before COLLECT / BUNDLE**, and re-signs:

```python
from PyInstaller.utils import osx as osxutils

bootloader_sdk = osxutils.get_macos_sdk_version(exe._bootloader_file('run', ''))
if bootloader_sdk < (26, 0, 0):
    raise RuntimeError('A bootloader built with macOS SDK 26+ is required.')
osxutils.set_macos_sdk_version(exe.name, *bootloader_sdk)
osxutils.sign_binary(exe.name, exe.codesign_identity, exe.entitlements_file)
# Only then COLLECT(...) and BUNDLE(...)
```

This is a project setting for the current PyInstaller, not a rule every Python GUI project should apply; projects that use Tk or different GUI dependencies need to revalidate. Do not arbitrarily label a bootloader actually built with an older SDK as 26. If the original bootloader is too old, rebuild it with a newer SDK following the [official PyInstaller procedure](https://pyinstaller.org/en/stable/bootloader-building.html), then restore its real version. These PyInstaller APIs include internal interfaces and must be rechecked on upgrade.

SDK version and minimum deployment version are separate. This approach does not change `minos`; the lowest macOS version the whole application supports still depends on Qt, Python, and other dependencies. Also confirm the Info.plist does not deliberately request an old-appearance compatibility mode.

After building, check the final SDK and run:

```sh
codesign --verify --deep --strict output/desktop/dist/RePDF.app
```

Strict verification in this build also found leftover top-level aliases of excluded Qt frameworks, such as `QtQml` and `QtPdf`. When removing a framework, also exclude the SYMLINK entries that point to it; do not just skip full resource signature verification. See [`collect_licenses.py`](../scripts/collect_licenses.py) and [`test_license_collection.py`](../tests/test_license_collection.py) for the implementation and tests.

## 10. Companion: the status bar must also avoid the window's rounded corners

The content pane, the settings button's right edge, and the status bar content use the same 12-point outer margin. The page control area no longer adds an extra 4 points on the right, so it does not drift from the pane's right edge.

QStatusBar draws temporary messages starting at a fixed x=6 in Qt, so setting contents margins alone does not move the message. `WorkspaceStatusBar` keeps the original `showMessage()`, `currentMessage()`, timeout, and signal behavior, and draws the text inside `contentsRect()`, avoiding the page widget on the right. It follows RePDF's theme where status bar items draw no borders; a project with other status widgets or frames should adjust the drawing accordingly.

## 11. Verification and troubleshooting

Run the toolbar group and native window tests first:

```sh
uv run --locked python -m pytest tests/test_window_chrome.py tests/test_toolbar_group_panel.py
```

The macOS native tests run a `QT_QPA_PLATFORM=cocoa` subprocess that checks button coordinates, resizing, title changes, narrow windows, the fixed settings button, and native full screen; the Windows native tests likewise need a real Windows platform. Passing offscreen only means the Qt layout and interaction logic pass.

After packaging, also run the native state test; the report's parent directory must already exist:

```sh
QT_QPA_PLATFORM=cocoa output/desktop/dist/RePDF.app/Contents/MacOS/repdf \
  --self-test-titlebar /private/tmp/repdf-titlebar.json
```

It uses separate temporary settings, switches normal window → native full screen → restore, and writes JSON plus `.normal.png`, `.fullscreen.png`, and `.restored.png`. The PNGs are renders of the Qt widgets and **do not include the native AppKit traffic lights**; check the `.app` itself for the native buttons' size, color, and actual clicks.

| Symptom | Check first |
| --- | --- |
| Traffic lights sit at the bottom edge of the toolbar | Whether `setToolbarStyle:` mistakenly uses `2`; the correct value is `4` |
| Toolbar frame aligns but icons sit low | Actual group padding and button centers; whether QToolBar still uses a 4-point margin |
| System buttons are smaller than Finder's | SDK of the launching process and the final packaged EXE; appearance compatibility settings |
| Full screen still leaves 78 points | Whether the native style mask is read directly and the sync timer is running |
| New-style full-screen toolbar is covered | Whether the empty NSToolbar is hidden and the real Qt toolbar kept |
| The three-dot overflow menu still appears | Whether `enable_group_panel()` is called, not just `group_sections()` |
| Settings button is pulled into the panel | Whether it is still in the QToolBar's actions instead of at the container's right end |
| First group is clipped when very narrow | Zero-size sentinel, group minimum size, and extension button space |
| Status text still hugs the left rounded corner | Whether QStatusBar's default x=6 painting is still used |
| Signature verification says a file does not exist | Leftover symlinks of excluded frameworks and packaged resource paths |

Finally, confirm manually on the real `.app` / EXE: all three color schemes, enabled / disabled states, blank-area toolbar dragging, control clicks, window edge resizing, cross-display DPI, the narrow-window panel, entering and leaving full screen, and the unsaved-changes confirmation on close. On Windows, also check Snap Layouts and the system menu.

## 12. Official API references

- [Qt window flags](https://doc.qt.io/qt-6/qt.html): `ExpandedClientAreaHint`, `NoTitleBarBackgroundHint`.
- [AppKit NSWindow.ToolbarStyle](https://developer.apple.com/documentation/appkit/nswindow/toolbarstyle-swift.enum): native toolbar styles.
- [Qt on macOS 26 Tahoe](https://www.qt.io/blog/qt-on-macos-26-tahoe): the relationship between the new and old appearance and the build toolchain.
- [PyInstaller: building the bootloader](https://pyinstaller.org/en/stable/bootloader-building.html).
- [Microsoft title bar design guidance](https://learn.microsoft.com/en-us/windows/apps/design/basics/titlebar-design).
