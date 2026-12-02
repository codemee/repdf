from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMainWindow, QMenu, QSlider, QToolButton, QWidgetAction

from repdf.toolbar import OverflowToolBar


def test_overflow_panel_preserves_groups_actions_menus_and_slider(qtbot):
    window = QMainWindow()
    qtbot.addWidget(window)
    toolbar = OverflowToolBar('Tools', window)
    toolbar.setMovable(False)
    toolbar.setFixedHeight(42)
    toolbar.setIconSize(QSize(20, 20))
    window.addToolBar(toolbar)
    first = QAction('Open', window)
    second = QAction('Save', window)
    toolbar.addAction(first)
    toolbar.addAction(second)
    toolbar.addSeparator()
    toggle = QAction('Annotations', window)
    toggle.setCheckable(True)
    toolbar.addAction(toggle)
    menu = QMenu('Options', window)
    menu.addAction('Option')
    primary = QAction('Export', window)
    toolbar.add_action_menu_group(primary, menu)
    toolbar.addSeparator()
    zoom = QAction('100%', window)
    toolbar.addAction(zoom)
    slider = QSlider(Qt.Orientation.Horizontal)
    slider.setRange(25, 200)
    slider.setValue(100)
    slider.setFixedWidth(120)
    toolbar.add_overflow_controls(slider, (slider,))
    toolbar.group_sections()
    toolbar.enable_group_panel()
    # Force every group into overflow regardless of the platform's font metrics
    # or application styles left by earlier tests in the full suite.
    window.resize(80, 200)
    window.show()
    qtbot.waitUntil(toolbar.overflow_button.isVisible)
    qtbot.waitUntil(lambda: not toolbar.widgetForAction(first).isVisible())
    toolbar._populate_overflow()

    rows = [action.defaultWidget() for action in toolbar.overflow_menu.actions()
            if isinstance(action, QWidgetAction)]
    assert len(rows) == 3
    actions_in_rows = [[button.defaultAction() for button in row.findChildren(QToolButton)
                        if button.defaultAction() is not None] for row in rows]
    assert actions_in_rows == [[first, second], [toggle, primary], [zoom]]
    arrow = next(button for button in rows[1].findChildren(QToolButton) if button.menu())
    assert arrow.menu() is menu
    panel_toggle = next(button for button in rows[1].findChildren(QToolButton)
                        if button.defaultAction() is toggle)
    panel_toggle.click()
    assert toggle.isChecked() and toolbar.widgetForAction(toggle).isChecked()
    toggle.setChecked(False)
    assert not panel_toggle.isChecked()
    panel_slider = rows[2].findChild(QSlider)
    assert not panel_slider.parentWidget().isHidden()
    panel_slider.setValue(150)
    assert slider.value() == 150
    slider.setValue(75)
    assert panel_slider.value() == 75
    # Rebuilding the popup leaves the original controls and actions intact.
    toolbar._populate_overflow()
    assert slider.value() == 75
    window.resize(1000, 200)
    qtbot.waitUntil(lambda: not toolbar.overflow_button.isVisible())
    assert all(toolbar.widgetForAction(action).isVisible() for action in (first, second, toggle, primary, zoom))


def test_status_zoom_stays_visible_when_reading_tools_overflow(qtbot):
    from repdf.app import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    window.resize(946, 600)
    window.show()
    qtbot.waitUntil(window.zoom_slider.isVisible)
    assert window.zoom_display.isVisible()
    assert window.zoom_reset_action not in window.toolbar.tool_actions()
    window.resize(320, 600)
    qtbot.waitUntil(window.toolbar.overflow_button.isVisible)
    assert window.zoom_display.isVisible() and window.zoom_slider.isVisible()
    window.resize(1500, 600)
    qtbot.waitUntil(lambda: not window.toolbar.overflow_button.isVisible())
    assert window.toolbar.widgetForAction(window.fit_action).isVisible()
