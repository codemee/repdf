import pytest
from PySide6.QtGui import QKeySequence

from test_proofreading import files, choose


def test_fit_and_actual_size_shortcuts(qtbot, tmp_path):
    window, (doc,) = files(qtbot, tmp_path, counts=(1,))
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    window._set_manual_zoom(125)
    for action, keys in ((window.fit_action, 'Ctrl+0'),
                         (window.zoom_reset_action, 'Ctrl+Alt+0')):
        assert action.shortcut() == QKeySequence(keys)
        assert action.shortcut().toString(QKeySequence.SequenceFormat.NativeText) in action.toolTip()
    qtbot.keySequence(window.zoom_slider, QKeySequence('Ctrl+0'))
    assert doc.fit_mode
    qtbot.keySequence(window.zoom_slider, QKeySequence('Ctrl+Alt+0'))
    assert not doc.fit_mode
    assert doc.zoom == 100


def test_numbered_tab_shortcuts_follow_current_order(qtbot, monkeypatch, tmp_path):
    from repdf.app import MainWindow, DocumentView
    from test_gui import ready_document

    monkeypatch.setattr(DocumentView, '_queue_all_renders', lambda self: None)
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    qtbot.keySequence(window, QKeySequence('Ctrl+9'))
    assert window.tabs.currentIndex() == -1
    docs = [ready_document(window, tmp_path / f'{i}.pdf', 1) for i in range(10)]
    window.tabs.tabBar().moveTab(9, 0)
    for number in range(1, 9):
        qtbot.keySequence(window.zoom_slider, QKeySequence(f'Ctrl+{number}'))
        assert window.tabs.currentIndex() == number - 1
    qtbot.keySequence(window.zoom_slider, QKeySequence('Ctrl+9'))
    assert window.current_document() is docs[8]
    while window.tabs.count() > 2:
        window.close_tab(window.tabs.count() - 1)
    qtbot.keySequence(window, QKeySequence('Ctrl+8'))
    assert window.tabs.currentIndex() == 1
    qtbot.keySequence(window, QKeySequence('Ctrl+1'))
    qtbot.keySequence(window, QKeySequence('Ctrl+9'))
    assert window.tabs.currentIndex() == 1


@pytest.mark.parametrize('mode', ['normal', 'fullscreen', 'comparison'])
def test_trim_and_annotation_shortcuts_in_each_view(qtbot, tmp_path, mode):
    window, docs = files(qtbot, tmp_path, trim=True)
    if mode == 'comparison':
        choose(docs)
    if mode != 'normal':
        window.fullscreen_action.trigger()
    target = window._fullscreen_preview or window
    target.activateWindow()
    qtbot.waitUntil(target.isActiveWindow)
    assert window.trim_view_action.shortcut() == QKeySequence('Alt+C')
    assert window.annotation_action.shortcut() == QKeySequence('Alt+D')
    for action in (window.trim_view_action, window.annotation_action):
        assert action.shortcut().toString(QKeySequence.SequenceFormat.NativeText) in action.toolTip()
    doc = window.current_document()
    before = doc.trim_view
    qtbot.keySequence(target, QKeySequence('Alt+C'))
    assert doc.trim_view != before
    qtbot.keySequence(target, QKeySequence('Alt+C'))
    assert doc.trim_view == before
    qtbot.keySequence(target, QKeySequence('Alt+D'))
    assert window.annotation_action.isChecked()
    panel = window.navigation.floating or target
    panel.activateWindow()
    qtbot.waitUntil(panel.isActiveWindow)
    qtbot.keySequence(panel, QKeySequence('Alt+D'))
    assert not window.annotation_action.isChecked()
    if mode != 'normal':
        assert window._fullscreen_preview is target and not target.closed
        target.close()
