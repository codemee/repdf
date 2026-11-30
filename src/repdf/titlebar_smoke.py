"""Exercise native title bar transitions inside the packaged macOS process."""
import ctypes as c
import json
import tempfile
import traceback
from pathlib import Path


def main(report_path):
    from PySide6.QtCore import QEventLoop, QSettings, QTimer
    from PySide6.QtWidgets import QApplication
    import repdf.app as module

    def settle():
        loop = QEventLoop()
        QTimer.singleShot(2500, loop.quit)
        loop.exec()

    report = {'ok': False, 'states': []}
    window = None
    app = QApplication([])
    module.configure_application(app)
    original_settings = module.QSettings
    with tempfile.TemporaryDirectory(prefix='repdf-titlebar-') as directory:
        settings = QSettings(str(Path(directory) / 'ui.ini'), QSettings.Format.IniFormat)
        module.QSettings = lambda *_args: settings
        try:
            window = module.MainWindow()
            window.show()
            settle()
            chrome = window._mac_titlebar
            api, native = chrome.api, chrome.api.window(window)

            def snapshot(phase):
                state = {
                    'phase': phase, 'visible': window.isVisible(),
                    'qt_fullscreen': window.isFullScreen(),
                    'native_fullscreen': api.fullscreen(native),
                    'timer_active': chrome.timer.isActive(),
                    'left_inset': chrome.row.contentsMargins().left(),
                    'qt_toolbar_visible': window.toolbar.isVisible(),
                    'native_toolbar_visible': api.send(api.send(native, 'toolbar'), 'isVisible', result=c.c_bool),
                }
                report['states'].append(state)
                window.grab().save(str(Path(report_path).with_suffix(f'.{phase}.png')))
                return state

            normal = snapshot('normal')
            api.send(native, 'toggleFullScreen:', None, result=None, types=(c.c_void_p,))
            settle()
            fullscreen = snapshot('fullscreen')
            api.send(native, 'toggleFullScreen:', None, result=None, types=(c.c_void_p,))
            settle()
            restored = snapshot('restored')
            assert normal['left_inset'] == restored['left_inset'] == chrome.LEFT_INSET
            assert fullscreen['native_fullscreen'] and fullscreen['left_inset'] == 0
            assert fullscreen['qt_toolbar_visible'] and not fullscreen['native_toolbar_visible']
            assert not restored['native_fullscreen'] and restored['native_toolbar_visible']
            report['ok'] = True
        except Exception:
            report['error'] = traceback.format_exc()
        finally:
            if window is not None:
                window.close()
            module.QSettings = original_settings
            Path(report_path).write_text(json.dumps(report, indent=2), encoding='utf-8')
    return 0 if report['ok'] else 1
