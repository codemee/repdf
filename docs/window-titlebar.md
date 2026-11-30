# PySide6：讓工具列兼任視窗標題列

[繁體中文](window-titlebar.md) | [English](window-titlebar.en.md)

[← README](../README.md) · [UI 設計參考](UI_DESIGN.md) · [實作與維護指南](IMPLEMENTATION.md)

本文件整理 RePDF 目前可供其他 **PySide6／Qt Widgets／QMainWindow** 專案移植的作法。macOS 概念參考 FEditor 的 egui 實作，但 Qt 的版面、原生事件及封裝處理不同，不能直接照搬 egui 的尺寸設定。

目前對照環境：macOS 26.5.2、Apple Silicon、PySide6／Qt 6.11.2、Python 3.13.1、PyInstaller 6.22.3。以下尺寸是 Qt 邏輯像素；macOS 下對應視窗座標的點，不是 Retina 實體像素。Windows 部分描述現有實作及其測試入口，不代表在這台 Mac 上驗證了 Windows 原生行為。

## 1. 平台策略

| 平台 | 標題列整合 | 視窗控制 | 拖曳與縮放 |
| --- | --- | --- | --- |
| macOS／`cocoa` | 保留系統標題列，使其透明，將 Qt 內容延伸到標題列 | 原生紅黃綠按鈕 | 空白處用 Qt 系統拖曳；邊緣縮放與綠色按鈕仍由 AppKit 處理 |
| Windows／`windows` | 收回原生標題列區域，Qt 工具列兼任標題列 | 自繪最小化、最大化、關閉按鈕 | Win32 非客戶區命中測試保留邊框縮放、拖曳與 Snap Layouts |
| Linux、`offscreen` 等 | 不啟用這兩個控制器的整合 | 維持原本行為 | 維持原本行為 |

控制器同時檢查 `sys.platform` 與 `QGuiApplication.platformName()`，避免在 macOS 的 offscreen 測試中把 Qt 測試視窗指標當成 AppKit 物件。

## 2. 移植時要讀哪些檔案

| 檔案 | 責任與移植範圍 |
| --- | --- |
| [`mac_titlebar.py`](../src/repdf/mac_titlebar.py) | macOS 原生橋接、頂部容器、全螢幕同步與拖曳；macOS 移植的主要來源 |
| [`window_chrome.py`](../src/repdf/window_chrome.py) | Windows 標題列容器、自繪控制鈕與原生事件處理 |
| [`toolbar.py`](../src/repdf/toolbar.py) | 完整群組溢出、`>>` 面板、QAction 與滑桿同步；不是 Qt 內建的功能 |
| [`app.py`](../src/repdf/app.py) | `_build_toolbar()`、控制器建立順序、`nativeEvent()` 轉交 |
| [`status_bar.py`](../src/repdf/status_bar.py) | 配套的狀態列左右留白，可獨立移植 |
| [`repdf.spec`](../packaging/repdf.spec) | 保留原始 bootloader SDK、重新簽章與 App bundle |
| [`build_desktop.py`](../scripts/build_desktop.py) | 最終 SDK、完整簽章、封裝功能與 DMG 驗證 |
| [`test_window_chrome.py`](../tests/test_window_chrome.py)、[`test_toolbar_group_panel.py`](../tests/test_toolbar_group_panel.py) | 原生幾何、全螢幕、固定設定按鈕與群組面板測試 |
| [`titlebar_smoke.py`](../src/repdf/titlebar_smoke.py) | 在正式封裝程序內驗證原生視窗狀態 |

移植時更換 `repdf.*` 匯入、翻譯函式、圖示來源、應用程式名稱與設定入口；不需要搬移 PDF、OCR 或閱讀器功能。複製原始碼時仍須遵守本專案的 [GPL-3.0-only 授權](../LICENSE)。

## 3. 建立工具列，再安裝標題列控制器

先建立所有工具、選單與群組，再建立控制器，最後才顯示視窗。控制器會移動既有工具列，不應另建一份相同工具列。

```python
# 假設已把這三個模組移到自己的專案並調整匯入。
from PySide6.QtWidgets import QMainWindow, QMenu
from myapp.toolbar import OverflowToolBar
from myapp.mac_titlebar import MacTitleBar
from myapp.window_chrome import WindowsChrome

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self._closing = False  # WindowsChrome.refresh_frame() 會檢查。
        self.toolbar = OverflowToolBar("Tools", self)
        self.toolbar.setMovable(False)
        self.toolbar.setFloatable(False)
        self.toolbar.setFixedHeight(42)
        self.addToolBar(self.toolbar)

        for name in ("Open", "Save"):
            action = self.toolbar.addAction(name)
            self.toolbar.widgetForAction(action).setFixedSize(34, 34)
        self.toolbar.addSeparator()  # 每個分隔區段是一組工具。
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

上例只示範接線；實際 QAction 要連到自己的功能、快捷鍵與未儲存確認流程。保留控制器的 Python 參照。已有 `nativeEvent()` 邏輯時，合併轉交順序，不要直接覆蓋其他原生處理。`setMenuWidget()` 也會佔用 QMainWindow 的頂部位置；若原專案已有自訂 menu widget，需合併版面。

## 4. macOS：Qt 設定與 AppKit 設定缺一不可

### 讓 Qt 內容延伸到標題列

Qt 6.9 以上先設定：

```python
owner.setWindowFlag(Qt.WindowType.ExpandedClientAreaHint)
owner.setWindowFlag(Qt.WindowType.NoTitleBarBackgroundHint)
owner.setAttribute(Qt.WidgetAttribute.WA_ContentsMarginsRespectsSafeArea, False)
```

這些旗標要在顯示視窗前設定。最後一項讓頂部容器可以進入標題列區域，不再自動避開整塊標題列。移植後仍需在有瀏海的螢幕與原生全螢幕下檢查內容邊界。

目前程式以 `hasattr()` 保留 Qt 6.9 之前的分支，但這份指南的驗證版本是 Qt 6.11.2；若要支援舊 Qt，需另外實測原生幾何與事件。

### 取得原生 NSWindow

在 Qt Cocoa 平台，`int(owner.winId())` 是 **NSView 指標，不是 NSWindow**。透過 Objective-C 的 `window` 訊息取得 NSWindow。只在 Qt 主執行緒建立、查詢與修改這些 AppKit 物件。

目前使用標準庫 `ctypes` 橋接 `libobjc`，不依賴 PyObjC。複製完整 `_AppKit` 類別，保留每個 `objc_msgSend` 呼叫的回傳型別與參數型別，尤其是指標、`NSInteger`、style mask 與 BOOL；不要用未宣告型別的通用呼叫取代。

原生視窗設定如下，完整呼叫見來源檔：

| API | 目前值 | 用途 |
| --- | --- | --- |
| `setStyleMask:` | 原遮罩 OR `1 << 15` | 加上 `FullSizeContentView`，保留其他視窗能力 |
| `setTitlebarAppearsTransparent:` | `True` | 標題列透明 |
| `setTitleVisibility:` | `1`（hidden） | 不畫標題文字；仍保留 `setWindowTitle()` 的標題內容 |
| `NSToolbar.setShowsBaselineSeparator:` | `False` | 不增加原生工具列底線 |
| `setToolbar:` | 空的 `NSToolbar` | 讓 AppKit 決定原生按鈕的排版 |
| `setToolbarStyle:` | **`4`（unifiedCompact）** | 採緊湊的原生標題列高度 |

`NSWindowToolbarStyle` 的順序是 `Automatic=0`、`Expanded=1`、`Preference=2`、`Unified=3`、`UnifiedCompact=4`。**`2` 不是 unifiedCompact**；這次曾因用錯值，讓紅黃綠按鈕落到 Qt 工具列下緣。數值應集中命名，並與 SDK 的 `AppKit/NSWindow.h` 對照。

`NSToolbar` 的目的只有讓系統排版紅黃綠按鈕；實際工具仍由 Qt 繪製。原生視窗保留 toolbar 後，釋放建立時持有的 Objective-C 參照，避免洩漏。每個 NSWindow 只安裝一次；原生 window 指標改變時重新設定。

## 5. 對齊紅黃綠按鈕：調整 Qt，不移動原生按鈕

目前 macOS 版面：

| 項目 | 數值 |
| --- | --- |
| 頂部容器高度 | 39 |
| QToolBar 高度 | 38 |
| 容器內距 | 左 78、上 0、右 12、下 1 |
| 全螢幕容器內距 | 左 0、上 0、右 12、下 1 |
| QToolBar QSS | `QToolBar { padding: 1px; }` |
| 一般工具按鈕 | 34 × 34，圖示 20 × 20 |
| 百分比文字按鈕 | 64 × 34 |
| 群組內水平間距 | 4 |

用 `owner.removeToolBar(owner.toolbar)` 將工具列移出 QMainWindow 的一般工具列區，再以 `row.addWidget(owner.toolbar, 1)` 放入頂部容器，最後呼叫 `owner.setMenuWidget(bar)`。容器固定高 39，避免 Qt 把它壓縮回一般標題列的高度。

這些數值要當作一組移植。Qt 工具列使用的單一 item margin 會同時影響兩個方向；只把 QSS 的上下 padding 改小、左右仍留 4，這次量測仍會得到 4 點版面內距，讓固定 34 點的群組往下偏。使用四邊一致的 `padding: 1px` 才消除這個問題。

測試要比較**真正的工具按鈕中心**與三個原生按鈕中心，不只比較整條工具列的矩形。工具列外框可以對齊，但裡面的固定高度群組仍可能偏移。

不要手動設定 `standardWindowButton()` 的 frame，也不要反覆補修其座標。AppKit 會在改標題、縮放及進出全螢幕時重新排版。需要改尺寸與對齊時，先區分是 Qt 內距問題、原生樣式問題，還是 SDK 外觀相容模式。

## 6. 原生全螢幕與空白處拖曳

### 以 NSWindow 狀態同步

不要只依賴 Qt 的 fullscreen 旗標。原生綠色按鈕與系統動畫可能和 Qt 狀態更新時機不同；目前直接讀 `NSWindow.styleMask & (1 << 14)`。

`MacTitleBar` 在 Show 時啟動 100 ms QTimer，Hide 時停止；`WinIdChange` 與 `WindowStateChange` 另排一次同步。狀態切換時：

| 狀態 | 左側預留 | 空的原生 NSToolbar | 真正的 Qt 工具列 |
| --- | --- | --- | --- |
| 一般視窗 | 78 | 顯示 | 顯示 |
| 原生全螢幕 | 0 | 隱藏 | 顯示 |
| 退出後 | 78 | 恢復顯示 | 顯示 |

macOS Tahoe 新版外觀的空 NSToolbar 會參與全螢幕自動隱藏，可能遮住下方 Qt 工具列。全螢幕時隱藏它，退出後再顯示；不要將真正的 Qt 工具列一起隱藏。同步時只在狀態不同時修改原生可見性與容器內距。

這是主視窗的 **macOS 原生全螢幕**，與 RePDF 的 F11／閱讀全螢幕預覽視窗是兩條不同流程。

### 僅讓空白處拖曳

在頂部容器與 QToolBar 裝 `WindowDragArea` event filter。空白處左鍵按下時只記錄螢幕座標，按住並移動超過 `QApplication.startDragDistance()` 才呼叫 `owner.windowHandle().startSystemMove()`；放開左鍵或雙按會清除待拖曳狀態，雙按時呼叫 `showMaximized()`／`showNormal()`。不要在按下時就啟動系統移動，否則單擊會進入原生移動流程，工具列的 hover 狀態會遺失。也不要在所有工具按鈕上攔截相同事件，否則按鈕點擊會變成拖曳。

目前雙按實作固定切換最大化／還原，沒有讀取 macOS「按兩下標題列」的使用者偏好；需要遵循該偏好的專案需另行處理。

## 7. `>>` 群組面板與固定的 `...` 設定按鈕

兩種按鈕用途不同：

- **`>>`**：只在工具放不下時出現，緊跟在最後一個仍顯示的群組之後（不是固定在工具列最右緣），展開隱藏工具群組，每個群組一列。
- **`...`**：固定在頂部容器最右側，開啟設定選單；不進入群組面板。

群組面板是 RePDF 的 `OverflowToolBar` 功能，Windows 與 macOS 共用：

1. 以 separator 劃分群組；下拉箭頭與其主按鈕應放在同一組。
2. 全部工具建立完畢後呼叫 `group_sections()`，以每個群組作為一個 Qt 溢出項目。
3. 安裝標題列時呼叫 **`enable_group_panel()`**。只移動工具列而漏掉這一步，會保留原本的三點選單行為。
4. 保留零尺寸的首項 sentinel，讓最前面的真實群組在很窄的視窗也能完整溢出，不會被 extension button 蓋住。
5. 面板按鈕共用原 QAction 與 QMenu；滑桿等控制項建立同步代理。不要把原控制項搬進面板，否則重建或關閉面板會破壞工具列。
6. QAction 保留在主視窗，讓隱藏群組的快捷鍵仍可使用；加寬後整組回到工具列。

設定按鈕建立時可先加入工具列；控制器再從工具列移除其 QWidgetAction，把原按鈕放到頂部 QHBoxLayout 的右端並 `show()`。這裡使用 `_menu_buttons` 是 `OverflowToolBar` 的內部資料結構，不是標準 QToolBar API；若其他專案從一開始就把設定按鈕建立在頂部容器內，可直接省略移出步驟。

容器右邊留 12，讓設定按鈕右緣對齊內容窗格。群組之間只保留分隔線與正常間距；縮放比例前不再放 expanding spacer，剩餘空間自然留在工具群組與固定設定按鈕之間。

## 8. Windows 移植要保留的原生處理

Windows 用不同控制器，不要把 macOS 的 NSWindow 選項套過去，也不要只改成 `FramelessWindowHint` 就視為完成。

- `WM_NCCALCSIZE`：交給 `DefWindowProcW` 保留原生左右／底部邊框，再收回頂部 caption 區。最大化時補回上緣縮放邊框，避免內容被裁切。
- `WM_NCHITTEST`：先判斷邊角縮放，再判斷控制鈕與工具列空白處。螢幕座標要保留正負號，換成 Qt 座標時處理 DPI。
- 最大化按鈕回傳 `HTMAXBUTTON`，並處理非客戶區滑鼠訊息，才能保留 Windows 11 Snap Layouts；只有 Qt `clicked` 訊號不夠。
- 應用程式圖示回傳 `HTSYSMENU`，空白拖曳區回傳 `HTCAPTION`，互動控制項回傳 `HTCLIENT`。
- 按鈕使用 Segoe Fluent Icons，缺少時改用 Segoe MDL2 Assets；最大化／還原符號要跟隨視窗狀態。非客戶區 hover 也要同步，不能只依靠 Qt enter／leave。
- 工具列高 42；程式圖示區 34 × 42、內含 24 × 24 圖示；三個視窗控制鈕各 46 × 42。設定與控制鈕在溢出工具列之外。
- `close` 連到主視窗既有 `close()`，保留未儲存確認；不要直接結束程序。

完整訊息順序、邊角代碼與 DPI 換算請使用 [`WindowsChrome.native_event()`](../src/repdf/window_chrome.py)，主視窗接線參照第 3 節。

## 9. macOS 按鈕看起來比較小：檢查最終執行檔 SDK

紅黃綠按鈕即使由系統繪製，也可能使用舊版外觀。這次原始碼測試使用的 Python 以 SDK 14.2 建置；macOS 26 下顯示舊版按鈕。切換 `unifiedCompact`／`unified`／`expanded` 本身並未改變這種差異。

uv 管理的 Python（python-build-standalone）以固定的舊 SDK 建置，不隨本機 SDK 變動：PicView 專案實測 3.13.1 為 14.2，3.11.18、3.12.16、3.13.18、3.14.10 皆為 15.0。因此 `uv run` 從原始碼執行一律顯示舊版小按鈕，與 Python 版本無關，需看打包版才能確認；Homebrew 的 Python 則隨本機 SDK 建置（3.15.2 為 26.5）。

檢查啟動程序，不能只看 Python 或 Qt 套件版本：

```sh
xcrun vtool -show-build .venv/bin/python
xcrun vtool -show-build output/desktop/dist/RePDF.app/Contents/MacOS/repdf
```

本次 PyInstaller 原始 bootloader 已使用 SDK 26.2，但 PyInstaller 在建立 EXE 時，為舊 Tk 相容性，主動把最終執行檔 SDK 改回 Python 的 14.2。**重編 bootloader 或換建置機，不保證最終 SDK 就會保留。**

RePDF 明確排除 Tk，因此在 `.spec` 的 **EXE 之後、COLLECT／BUNDLE 之前**恢復 bootloader 真正使用的 SDK，並重新簽章：

```python
from PyInstaller.utils import osx as osxutils

bootloader_sdk = osxutils.get_macos_sdk_version(exe._bootloader_file('run', ''))
if bootloader_sdk < (26, 0, 0):
    raise RuntimeError('A bootloader built with macOS SDK 26+ is required.')
osxutils.set_macos_sdk_version(exe.name, *bootloader_sdk)
osxutils.sign_binary(exe.name, exe.codesign_identity, exe.entitlements_file)
# 接著才 COLLECT(...) 與 BUNDLE(...)
```

這是對目前 PyInstaller 的專案設定，不是所有 Python GUI 專案都應套用的通則；使用 Tk 或不同 GUI 相依的專案需重新驗證。不要把實際以舊 SDK 建置的 bootloader 任意標成 26。若原始 bootloader 太舊，先依 [PyInstaller 官方流程](https://pyinstaller.org/en/stable/bootloader-building.html)用新版 SDK 重建，再恢復其實際版本。這些 PyInstaller API 包含內部介面，升級時須重新檢查。

SDK 版本與最低部署版本是兩件事。本作法不修改 `minos`；整個應用程式能支援的最低 macOS 版本仍取決於 Qt、Python 與其他相依套件。也要確認 Info.plist 沒有刻意要求舊外觀相容模式。

建置後檢查最終 SDK，並執行：

```sh
codesign --verify --deep --strict output/desktop/dist/RePDF.app
```

本次嚴格驗證也找出被排除 Qt framework 殘留的頂層 alias，例如 `QtQml`、`QtPdf`。移除 framework 時，需同步排除指向它們的 SYMLINK 項目；不要只略過完整資源簽章驗證。實作與測試見 [`collect_licenses.py`](../scripts/collect_licenses.py) 與 [`test_license_collection.py`](../tests/test_license_collection.py)。

## 10. 配套：狀態列也要避開視窗圓角

內容窗格、設定按鈕右緣與狀態列內容採相同的 12 點外側留白。頁碼控制區右側不再額外加 4 點，避免與窗格右緣錯開。

QStatusBar 的暫存訊息繪製位置在 Qt 中固定從 x=6 開始，單純設定 contents margins 不會移動訊息。`WorkspaceStatusBar` 保留原本 `showMessage()`、`currentMessage()`、逾時與訊號行為，改在 `contentsRect()` 內繪製文字，並避開右側頁碼元件。它依 RePDF「狀態列項目不畫框線」的主題設計；有其他狀態元件或外框的專案應一併調整繪製。

## 11. 驗證與故障對照

先跑工具列群組與原生視窗測試：

```sh
uv run --locked python -m pytest tests/test_window_chrome.py tests/test_toolbar_group_panel.py
```

macOS 原生測試透過 `QT_QPA_PLATFORM=cocoa` 子程序檢查按鈕座標、縮放、改標題、窄視窗、固定設定按鈕與原生全螢幕；Windows 的原生測試同樣需要實際 Windows 平台。offscreen 通過只代表 Qt 版面與互動邏輯通過。

封裝後另跑原生狀態測試；報告的父目錄需先存在：

```sh
QT_QPA_PLATFORM=cocoa output/desktop/dist/RePDF.app/Contents/MacOS/repdf \
  --self-test-titlebar /private/tmp/repdf-titlebar.json
```

它使用獨立暫存設定，切換一般視窗 → 原生全螢幕 → 還原，輸出 JSON 與 `.normal.png`、`.fullscreen.png`、`.restored.png`。PNG 是 Qt widget 的畫面，**不包含 AppKit 原生紅黃綠按鈕**；原生按鈕的大小、顏色與實際點擊仍須查看 `.app` 本身。

| 現象 | 優先檢查 |
| --- | --- |
| 紅黃綠按鈕落在工具列下緣 | `setToolbarStyle:` 是否誤用 `2`；正確為 `4` |
| 工具列外框對齊，但圖示偏下 | 實際群組內距、按鈕中心；QToolBar 是否仍使用 4 點 margin |
| 系統按鈕比 Finder 小 | 啟動程序與最終封裝 EXE 的 SDK、外觀相容設定 |
| 全螢幕仍空出 78 點 | 是否直接讀 native style mask、同步計時器是否運作 |
| 新版全螢幕工具列被遮住 | 是否隱藏空 NSToolbar、保留真正 Qt 工具列 |
| 仍顯示三點溢出選單 | 是否呼叫 `enable_group_panel()`，而非只呼叫 `group_sections()` |
| 設定按鈕被收進面板 | 是否仍留在 QToolBar 的 actions 中，而非容器右端 |
| 很窄時第一組被截斷 | 零尺寸 sentinel、群組最小尺寸與 extension button 空間 |
| 狀態文字仍貼近左側圓角 | 是否仍由 QStatusBar 預設 x=6 繪製 |
| 簽章驗證說檔案不存在 | 檢查被排除 framework 殘留的符號連結及封裝資源路徑 |

最後以實際 `.app`／EXE 手動確認：三種配色、啟用／停用狀態、工具列空白處拖曳、控制項點擊、視窗邊緣縮放、跨螢幕 DPI、窄視窗面板、全螢幕進出，以及關閉時的未儲存確認。Windows 另外檢查 Snap Layouts 與系統選單。

## 12. 官方 API 參考

- [Qt 視窗旗標](https://doc.qt.io/qt-6/qt.html)：`ExpandedClientAreaHint`、`NoTitleBarBackgroundHint`。
- [AppKit NSWindow.ToolbarStyle](https://developer.apple.com/documentation/appkit/nswindow/toolbarstyle-swift.enum)：原生工具列樣式。
- [Qt on macOS 26 Tahoe](https://www.qt.io/blog/qt-on-macos-26-tahoe)：新舊外觀與建置工具鏈的關係。
- [PyInstaller：建置 bootloader](https://pyinstaller.org/en/stable/bootloader-building.html)。
- [Microsoft 標題列設計指南](https://learn.microsoft.com/en-us/windows/apps/design/basics/titlebar-design)。
