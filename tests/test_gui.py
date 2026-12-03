from pathlib import Path

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QImage, QKeySequence
from PySide6.QtWidgets import QFileDialog, QMessageBox
from pypdf import PdfReader, PdfWriter
from shiboken6 import isValid

from repdf.app import DocumentView, MainWindow, load_app_icon
from repdf import __version__


def ready_document(window, path, count, *, zoom=100):
    doc = window._new_document(path)
    doc.zoom = zoom
    doc.loaded(count)
    window.zoom_slider.blockSignals(True)
    window.zoom_slider.setValue(zoom)
    window.zoom_slider.blockSignals(False)
    window._sync_controls()
    return doc


def test_split_workspace_moves_tabs_and_prunes_missing_files(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(DocumentView, '_queue_all_renders', lambda self: None)
    paths = [tmp_path / f'{name}.pdf' for name in ('one', 'two', 'three')]
    for path in paths:
        writer = PdfWriter()
        writer.add_blank_page(width=300, height=400)
        with path.open('wb') as stream:
            writer.write(stream)
    window = MainWindow()
    qtbot.addWidget(window)
    window.resize(1200, 800)
    window.show()
    docs = [ready_document(window, path, 1) for path in paths]
    first = window.tabs
    docs[1].include_checkbox.setChecked(True)
    assert window.workspace.transfer(docs[1].document_id, first, 'right')
    right = window.workspace.pane_for(docs[1])
    assert right is not first
    qtbot.wait(50)
    assert isValid(docs[1].include_checkbox)
    assert isValid(docs[1].close_button)
    assert docs[1].include_checkbox.isChecked()
    assert window.workspace.transfer(docs[2].document_id, right, 'bottom')
    bottom = window.workspace.pane_for(docs[2])
    qtbot.wait(50)
    assert isValid(docs[2].include_checkbox)
    assert isValid(docs[2].close_button)
    assert len(window.workspace.panes) == 3
    assert len(window.ordered_documents()) == 3
    assert docs[2].include_checkbox.parent() is bottom.tabBar()
    assert docs[2].close_button.parent() is bottom.tabBar()
    assert bottom.frame.property('activePane') is True
    assert first.frame.property('activePane') is False
    window.workspace.activate(first)
    assert window.workspace.active is first
    assert first.frame.property('activePane') is True
    assert bottom.frame.property('activePane') is False
    first.setCurrentWidget(docs[0])
    state = window.workspace.state()
    assert state['active'] == str(paths[0])
    window.close()

    paths[1].unlink()
    restored = MainWindow()
    qtbot.addWidget(restored)
    restored.show()
    qtbot.waitUntil(lambda: len(restored.documents) == 2)
    assert {doc.source_path for doc in restored.documents.values()} == {paths[0], paths[2]}
    assert len(restored.workspace.panes) == 2
    assert restored.current_document().source_path == paths[0]
    restored.close()

    paths[0].unlink()
    last = MainWindow()
    qtbot.addWidget(last)
    last.show()
    qtbot.waitUntil(lambda: len(last.documents) == 1)
    assert last.current_document().source_path == paths[2]
    assert len(last.workspace.panes) == 1
    assert last.workspace.drop_marker.parentWidget() is not None
    last.close()


def test_split_only_resizes_target_and_aligns_scrollbar_tracks(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(DocumentView, '_queue_all_renders', lambda self: None)
    window = MainWindow()
    qtbot.addWidget(window)
    window.resize(1200, 800)
    window.show()
    try:
        paths = [tmp_path / f'{index}.pdf' for index in range(4)]
        for path in paths:
            writer = PdfWriter()
            writer.add_blank_page(width=300, height=400)
            with path.open('wb') as stream:
                writer.write(stream)
        docs = [ready_document(window, path, 1) for path in paths]
        first = window.tabs
        assert window.workspace.transfer(docs[1].document_id, first, 'right')
        qtbot.waitUntil(lambda: first.width() > 100)
        outer = first.frame.parentWidget()
        outer.setSizes([700, 400])
        qtbot.waitUntil(lambda: first.width() > 600)
        original_width = first.width()
        right = window.workspace.pane_for(docs[1])
        assert window.workspace.transfer(docs[2].document_id, right, 'right')
        rightmost = window.workspace.pane_for(docs[2])
        qtbot.waitUntil(lambda: right.width() > 100 and rightmost.width() > 100)
        assert abs(first.width() - original_width) <= 2
        assert abs(right.width() - rightmost.width()) <= 2
        scroll_tops = [pane.currentWidget().scroll_area.verticalScrollBar().mapToGlobal(QPoint()).y()
                       for pane in (first, right, rightmost)]
        assert max(scroll_tops) - min(scroll_tops) <= 1

        original_right_width = right.width()
        assert window.workspace.transfer(docs[3].document_id, right, 'bottom')
        bottom = window.workspace.pane_for(docs[3])
        qtbot.waitUntil(lambda: bottom.height() > 100)
        assert abs(first.width() - original_width) <= 2
        assert abs(right.width() - original_right_width) <= 2
        assert abs(right.height() - bottom.height()) <= 2
    finally:
        window.close()


def test_all_state_buttons_use_borderless_hover_colors(qtbot, monkeypatch):
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QIcon, QPalette
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(DocumentView, '_queue_all_renders', lambda self: None)
    window = MainWindow()
    qtbot.addWidget(window)
    doc = ready_document(window, Path('sample.pdf'), 1)
    doc.page_sizes[0] = (300, 400)
    window._sync_controls()
    window.resize(1400, 760)
    window.show()
    qtbot.waitExposed(window)
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    window.annotation_tools_action.setChecked(True)
    buttons = [window.toolbar.widgetForAction(action) for action in (
        window.copy_text_action, window.region_ocr_action, window.extract_image_action)]
    buttons += [window.toolbar.widgetForAction(action) for action in (window.bookmark_action,window.fit_action)]
    window.search_controller.open()
    panel = window.search_controller.panel
    buttons += [panel.regular_expression, panel.case_sensitive, panel.whole_word]

    def pixel(button, x, y):
        image = button.grab().toImage()
        ratio = image.devicePixelRatio()
        return image.pixelColor(round(x * ratio), round(y * ratio)).name()

    for mode, selected, hovered in (('light', '#e7ebf0', '#d8e3f3'),
                                     ('dark', '#3b2a56', '#4d376e')):
        window._theme_controller.set_mode(mode)
        for button in buttons:
            assert button.property('stateButton') is True
            qtbot.mouseMove(window.statusBar())
            button.setChecked(True)
            assert pixel(button, 17, 29) == selected
            assert pixel(button, 17, 0) != QApplication.palette().color(QPalette.ColorRole.Highlight).name()
            for icon_mode in (QIcon.Mode.Normal, QIcon.Mode.Active):
                icon = button.icon().pixmap(QSize(48, 48), icon_mode, QIcon.State.On).toImage()
                color = max((icon.pixelColor(x, y) for x in range(icon.width()) for y in range(icon.height())),
                            key=lambda value: value.alpha())
                assert color.name() == QApplication.palette().buttonText().color().name()
            qtbot.mouseMove(button, pos=QPoint(17, 17))
            def assert_hovered():
                assert pixel(button, 17, 29) == hovered, button.objectName()
            qtbot.waitUntil(assert_hovered)
            qtbot.mouseMove(window.statusBar())
            assert pixel(button, 17, 29) == selected
            button.setChecked(False)


def test_toolbar_overflow_popup_and_resize(qtbot, monkeypatch):
    monkeypatch.setattr(DocumentView, "_queue_all_renders", lambda self: None)
    window = MainWindow()
    qtbot.addWidget(window)
    ready_document(window, Path("sample.pdf"), 2)
    window.resize(520, 600)
    window.show()
    toolbar = window.toolbar
    qtbot.waitUntil(toolbar.overflow_button.isVisible)
    assert toolbar.overflow_button.size().width() == 32
    assert toolbar.overflow_button.size().height() == 32
    assert toolbar.overflow_button.geometry().bottom() < 42
    observed = []

    def use_menu():
        observed.append(toolbar.overflow_menu.isVisible())
        observed.append(window.theme_action in toolbar.overflow_menu.actions())
        observed.append(window.spread_action.isEnabled())
        toolbar.overflow_menu.setActiveAction(window.theme_action)
        qtbot.keyClick(toolbar.overflow_menu, Qt.Key.Key_Return)

    old_theme = window._theme_controller.mode
    QTimer.singleShot(100, use_menu)
    qtbot.mouseClick(toolbar.overflow_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: window._theme_controller.mode != old_theme)
    assert observed == [True, True, False]
    window.resize(320, 240)
    qtbot.waitUntil(lambda: window.width() == 320 and window.height() == 240)
    assert toolbar.overflow_button.isVisible()
    qtbot.waitUntil(lambda: toolbar.overflow_button.geometry().right() < toolbar.width())
    window.resize(1500, 600)
    qtbot.waitUntil(lambda: not toolbar.overflow_button.isVisible())
    assert window.toolbar.widgetForAction(window.export_action).isVisible()
    assert window.toolbar.widgetForAction(window.split_action).isVisible()
    assert not window.odd_checkbox.isVisible() and not window.even_checkbox.isVisible()
    assert window.theme_action in window.preferences_menu.actions()
    window.resize(520, 600)
    qtbot.waitUntil(toolbar.overflow_button.isVisible)
    toolbar._populate_overflow()
    assert toolbar.overflow_menu.actions().count(window.theme_action) == 1


def test_status_zoom_controls_stay_available_with_toolbar_overflow(qtbot, monkeypatch):
    from PySide6.QtWidgets import QCheckBox, QSlider

    monkeypatch.setattr(DocumentView, "_queue_all_renders", lambda self: None)
    window = MainWindow()
    qtbot.addWidget(window)
    doc = ready_document(window, Path("sample.pdf"), 4)
    window.resize(320, 600)
    window.show()
    toolbar = window.toolbar
    qtbot.waitUntil(toolbar.overflow_button.isVisible)
    toolbar._populate_overflow()
    assert toolbar.overflow_menu.findChild(QSlider) is None
    slider = window.zoom_slider
    assert window.statusBar().isAncestorOf(slider)
    assert window.statusBar().isAncestorOf(window.zoom_display)
    assert window.zoom_controls.isVisible() and slider.isVisible()
    assert window.zoom_controls.geometry().right() < window.page_controls.geometry().left()
    assert window.statusBar().rect().contains(window.status_controls.geometry())
    assert slider.x() - (window.zoom_display.x() + window.zoom_display.width()) == 2
    assert window.status_separator.isVisible()
    assert window.page_controls.x() - (window.zoom_controls.x() + window.zoom_controls.width()) == 13
    slider.setValue(125)
    assert window.zoom_slider.value() == 125
    assert doc.zoom == 125
    assert window.zoom_reset_action.text() == '125%'
    assert window.zoom_reset_action not in toolbar.overflow_menu.actions()
    window.statusBar().showMessage('A long operation status message ' * 10)
    assert window.zoom_controls.isVisible() and window.page_controls.isVisible()
    window.zoom_display.click()
    assert slider.value() == 100 and doc.zoom == 100
    checkboxes = toolbar.overflow_menu.findChildren(QCheckBox)
    assert not checkboxes
    doc.page_cards[0].parity_button.click()
    assert window.odd_checkbox.isChecked()
    window.resize(1400, 600)
    qtbot.waitUntil(lambda: window.width() == 1400)
    qtbot.wait(20)
    assert slider.x() - (window.zoom_display.x() + window.zoom_display.width()) == 2
    assert window.page_controls.x() - (window.zoom_controls.x() + window.zoom_controls.width()) == 13


def test_drag_preview_animates_and_cancel_restores_order(qtbot, monkeypatch) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    monkeypatch.setattr(DocumentView, "_queue_all_renders", lambda self: None)
    window.zoom_slider.setValue(25)
    doc = ready_document(window, Path("sample.pdf"), 4, zoom=25)
    window.show()
    qtbot.wait(50)
    host = doc.grid_host
    original = [card.pos() for card in doc.page_cards]
    source = doc.page_cards[3]
    host.begin_drag(source)
    target = host._slots[0]
    host.preview_at(QPoint(target.left() + 2, target.center().y()))
    assert host._insertion == 0
    assert doc.page_order == [0, 1, 2, 3]
    assert not source.isVisible()
    qtbot.waitUntil(lambda: doc.page_cards[0].pos() == original[1])
    # Hit testing still uses the original position after its card has moved.
    host.preview_at(QPoint(target.left() + 2, target.center().y()))
    assert host._insertion == 0
    host.finish_drag()
    qtbot.waitUntil(lambda: [card.pos() for card in doc.page_cards] == original)
    assert source.isVisible()
    assert doc.page_order == [0, 1, 2, 3]


def test_drag_insertion_commits_preview_order_across_rows(qtbot, monkeypatch) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    monkeypatch.setattr(DocumentView, "_queue_all_renders", lambda self: None)
    window.zoom_slider.setValue(25)
    doc = ready_document(window, Path("sample.pdf"), 8, zoom=25)
    window.show()
    qtbot.wait(50)
    host = doc.grid_host
    host.begin_drag(doc.page_cards[0])
    target = host._slots[-1]
    host.preview_at(QPoint(target.right(), target.center().y()))
    assert host._insertion == 7
    doc._insert_page(0, host._insertion)
    host.finish_drag()
    assert doc.page_order == [1, 2, 3, 4, 5, 6, 7, 0]
    assert [doc.grid.itemAt(i).widget().page_index for i in range(8)] == doc.page_order
    host.begin_drag(doc.page_cards[0])
    target = host._slots[1]
    host.preview_at(QPoint(target.left(), target.center().y()))
    doc._insert_page(0, host._insertion)
    host.finish_drag()
    assert doc.page_order == [1, 0, 2, 3, 4, 5, 6, 7]


def test_drag_thumbnail_contains_preview_and_is_bounded(qtbot) -> None:
    from repdf.widgets import PageCard

    card = PageCard(0, 600)
    qtbot.addWidget(card)
    image = QImage(600, 800, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.red)
    card.set_image(image)
    card.show()
    thumbnail = card.drag_pixmap()
    assert not thumbnail.isNull()
    assert thumbnail.width() <= 180
    assert thumbnail.height() <= 240
    assert thumbnail.toImage().pixelColor(thumbnail.width() // 2, thumbnail.height() // 2).red() == 255


def test_initial_controls(qtbot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    assert window.zoom_slider.minimum() == 25
    assert window.zoom_slider.maximum() == 200
    assert window.zoom_slider.value() == 100
    assert not window.export_action.isEnabled()
    assert not window.split_action.isEnabled()
    assert not window.odd_checkbox.isEnabled()
    assert not load_app_icon().isNull()


def test_platform_close_shortcut_closes_only_current_tab(qtbot, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(DocumentView, "_queue_all_renders", lambda self: None)
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    first = ready_document(window, tmp_path / "first.pdf", 1)
    second = ready_document(window, tmp_path / "second.pdf", 1)
    third = ready_document(window, tmp_path / "third.pdf", 1)
    first.page_cards[0].checkbox.click()
    window.tabs.setCurrentWidget(second)
    window.activateWindow()
    qtbot.wait(50)
    assert window.close_tab_action.shortcuts() == QKeySequence.keyBindings(QKeySequence.StandardKey.Close)
    assert "W" in second.close_button.toolTip()
    window._set_export_running(True)
    assert not window.close_tab_action.isEnabled()
    window._set_export_running(False)
    # Qt maps Command on macOS to ControlModifier as used by StandardKey.Close.
    qtbot.keyClick(window, Qt.Key.Key_W, Qt.KeyboardModifier.ControlModifier)
    assert window.ordered_documents() == [first, third]
    assert first.selected_pages == {0}
    assert window.current_document() is third
    if QKeySequence("Ctrl+F4") in window.close_tab_action.shortcuts():
        qtbot.keyClick(window, Qt.Key.Key_F4, Qt.KeyboardModifier.ControlModifier)
    else:
        window.close_tab_action.trigger()
    assert window.ordered_documents() == [first]
    window.close_tab_action.trigger()
    assert window.tabs.count() == 0
    assert not window.close_tab_action.isEnabled()
    assert window.isVisible()


def test_toolbar_shortcuts_and_zoom_limits(qtbot, monkeypatch) -> None:
    calls = []
    monkeypatch.setattr(MainWindow, "choose_pdf", lambda self: calls.append("open"))
    monkeypatch.setattr(MainWindow, "choose_output", lambda self: calls.append("export"))
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    window.activateWindow()
    qtbot.wait(50)
    assert window.toolbar.widgetForAction(window.open_action).defaultAction() is window.open_action
    assert window.toolbar.widgetForAction(window.export_action) is not None
    for action in (window.open_action,window.export_action):
        assert not action.icon().isNull()
    assert window.zoom_reset_action.icon().isNull()
    assert window.zoom_in_action not in window.toolbar.tool_actions()
    assert window.zoom_out_action not in window.toolbar.tool_actions()
    display_width = window.zoom_display.width()
    qtbot.keyClick(window, Qt.Key.Key_O, Qt.KeyboardModifier.ControlModifier)
    qtbot.keyClick(window, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
    assert calls == ["open"]
    monkeypatch.setattr(window.saving, "choose", lambda save_as=False: calls.append("save_as" if save_as else "save"))
    window.save_action.setEnabled(True)
    qtbot.keyClick(window, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
    assert calls == ["open", "save"]
    window.save_as_action.setEnabled(True)
    qtbot.keyClick(window, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    assert calls == ["open", "save", "save_as"]
    qtbot.keyClick(window, Qt.Key.Key_Equal, Qt.KeyboardModifier.ControlModifier)
    assert window.zoom_slider.value() == 125
    qtbot.keyClick(window, Qt.Key.Key_Minus, Qt.KeyboardModifier.ControlModifier)
    assert window.zoom_slider.value() == 100
    window.zoom_slider.setValue(200)
    assert not window.zoom_in_action.isEnabled()
    qtbot.keyClick(window, Qt.Key.Key_0, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier)
    assert window.zoom_slider.value() == 100
    assert window.zoom_in_action.isEnabled()
    window.zoom_slider.setValue(25)
    assert not window.zoom_out_action.isEnabled()
    assert window.zoom_reset_action.text() == "25%"
    assert window.zoom_display.width() == display_width
    window.resize(320, 600)
    qtbot.waitUntil(lambda: not window.toolbar.widgetForAction(window.search_action).isVisible())
    qtbot.keyClick(window, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
    assert window.search_controller.opened


def test_failed_load_resets_title_and_open_action(qtbot, monkeypatch, tmp_path) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    doc = window._new_document(tmp_path / "bad.pdf")
    window._pdf_load_failed(doc.document_id, "無法讀取")
    assert "bad.pdf" not in window.windowTitle()
    assert window.open_action.isEnabled()
    assert window.tabs.count() == 0


def test_page_selection_updates_bulk_states(qtbot, monkeypatch, tmp_path: Path) -> None:
    source = tmp_path / "sample.pdf"
    writer = PdfWriter()
    for _ in range(4):
        writer.add_blank_page(width=300, height=420)
    with source.open("wb") as stream:
        writer.write(stream)

    window = MainWindow()
    qtbot.addWidget(window)
    monkeypatch.setattr(DocumentView, "_queue_all_renders", lambda self: None)
    doc = ready_document(window, source, 4)

    doc.page_cards[0].checkbox.click()
    assert doc.selected_pages == {0}
    assert window.odd_checkbox.checkState() == Qt.CheckState.PartiallyChecked
    assert window.export_action.isEnabled()
    assert window.split_action.isEnabled()

    window.odd_checkbox.click()
    assert {0, 2} <= doc.selected_pages
    assert window.odd_checkbox.checkState() == Qt.CheckState.Checked


def test_zoom_is_debounced(qtbot, monkeypatch) -> None:
    calls = []
    monkeypatch.setattr(DocumentView, "_queue_all_renders", lambda self: calls.append(self.document_id))
    window = MainWindow()
    qtbot.addWidget(window)
    doc = ready_document(window, Path("sample.pdf"), 1)
    window.zoom_slider.setValue(120)
    window.zoom_slider.setValue(140)
    qtbot.wait(300)
    assert calls == [doc.document_id]
    assert window.zoom_reset_action.text() == "140%"


def test_pdf_loads_and_renders_page_previews(qtbot, tmp_path: Path) -> None:
    source = tmp_path / "preview.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=420)
    writer.add_blank_page(width=420, height=300)
    with source.open("wb") as stream:
        writer.write(stream)

    window = MainWindow()
    qtbot.addWidget(window)
    window.load_pdf(source)
    doc = window.current_document()

    qtbot.waitUntil(lambda: len(doc.page_cards) == 2, timeout=5_000)
    # Assert the 100% rendering scale independently of the initial Fit timer.
    doc.set_zoom(100)
    qtbot.waitUntil(
        lambda: all(not card.preview.pixmap().isNull() for card in doc.page_cards)
        and doc.page_cards[0].preview.pixmap().width() == 400,
        timeout=10_000,
    )
    assert window.windowTitle() == f"RePDF {__version__}"
    assert window.tabs.tabToolTip(0) == str(source.resolve())
    assert doc.page_cards[0].preview.pixmap().width() == 400


def test_reorder_keeps_original_parity_and_export_order(qtbot, monkeypatch, tmp_path: Path) -> None:
    source = tmp_path / "source.pdf"
    output = tmp_path / "reordered.pdf"
    writer = PdfWriter()
    for width in (200, 300, 400, 500):
        writer.add_blank_page(width=width, height=width + 100)
    with source.open("wb") as stream:
        writer.write(stream)

    window = MainWindow()
    qtbot.addWidget(window)
    monkeypatch.setattr(DocumentView, "_queue_all_renders", lambda self: None)
    monkeypatch.setattr(QMessageBox, "information", lambda *_args: None)
    doc = ready_document(window, source, 4)

    doc._move_page(0, 2)
    doc._move_page(3, 1)
    assert doc.page_order == [3, 1, 2, 0]
    assert [doc.grid.itemAt(index).widget().page_index for index in range(4)] == doc.page_order

    window.odd_checkbox.click()
    assert doc.selected_pages == {0, 2}
    assert doc.page_cards[0].checkbox.isChecked()
    assert doc.page_cards[2].checkbox.isChecked()
    assert window.odd_checkbox.checkState() == Qt.CheckState.Checked

    window._start_export(output)
    qtbot.waitUntil(lambda: not window._export_running, timeout=5_000)
    reader = PdfReader(output)
    assert [int(page.mediabox.width) for page in reader.pages] == [400, 200]


def test_split_uses_display_order_and_save_dialog(qtbot, monkeypatch, tmp_path) -> None:
    source = tmp_path / "source.pdf"
    writer = PdfWriter()
    for width in (200, 300, 400):
        writer.add_blank_page(width=width, height=500)
    with source.open("wb") as stream:
        writer.write(stream)
    window = MainWindow()
    qtbot.addWidget(window)
    monkeypatch.setattr(DocumentView, "_queue_all_renders", lambda self: None)
    monkeypatch.setattr(QMessageBox, "information", lambda *_args: None)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args: (str(tmp_path / "single.pdf"), ""))
    doc = ready_document(window, source, 3)
    doc._move_page(2, 0)
    window.odd_checkbox.click()
    window.choose_split_output()
    assert not window.split_action.isEnabled()
    assert not window.export_action.isEnabled()
    qtbot.waitUntil(lambda: not window._export_running, timeout=5_000)
    assert window.split_action.isEnabled()
    assert not (tmp_path / "single.pdf").exists()
    assert [int(PdfReader(tmp_path / f"single_{i:02d}.pdf").pages[0].mediabox.width)
            for i in (1, 2)] == [400, 200]
    existing = tmp_path / "single_01.pdf"
    before = existing.read_bytes()
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.StandardButton.No)
    window.choose_split_output()
    assert not window._export_running
    assert existing.read_bytes() == before


def test_tabs_keep_independent_state_and_output_scope(qtbot, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(DocumentView, "_queue_all_renders", lambda self: None)
    window = MainWindow()
    qtbot.addWidget(window)
    a = ready_document(window, tmp_path / "a.pdf", 4, zoom=25)
    a.page_cards[0].checkbox.click()
    a._move_page(3, 0)
    b = ready_document(window, tmp_path / "b.pdf", 4, zoom=150)
    window.odd_checkbox.click()
    assert a.selected_pages == {0}
    assert b.selected_pages == {0, 2}
    assert window.tabs.tabText(0) == "a *"
    assert window.tabs.tabText(1) == "b"
    assert window.windowTitle() == f"RePDF {__version__}"
    assert window.tabs.tabToolTip(1) == str(b.source_path)
    assert not a.include_checkbox.isChecked()
    assert not b.include_checkbox.isChecked()
    assert [item.source for item in window.output_selection()] == [b.source_path]
    a.include_checkbox.setChecked(True)
    assert window.current_document() is b
    assert [item.source for item in window.output_selection()] == [a.source_path]
    b.include_checkbox.setChecked(True)
    window.tabs.tabBar().moveTab(1, 0)
    assert [item.source for item in window.output_selection()] == [b.source_path, a.source_path]
    assert window.output_selection()[0].pages == (0, 2)
    window.tabs.setCurrentWidget(a)
    assert window.zoom_slider.value() == 25
    assert a.page_order == [3, 0, 1, 2]
    assert window.odd_checkbox.checkState() == Qt.CheckState.PartiallyChecked
    window.tabs.setCurrentWidget(b)
    assert window.zoom_slider.value() == 150
    assert window.odd_checkbox.checkState() == Qt.CheckState.Checked


def test_checked_empty_tab_uses_current_page_for_export_only(qtbot, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(DocumentView, "_queue_all_renders", lambda self: None)
    window = MainWindow()
    qtbot.addWidget(window)
    a = ready_document(window, tmp_path / "a.pdf", 2)
    b = ready_document(window, tmp_path / "b.pdf", 2)
    b.page_cards[0].checkbox.click()
    a.include_checkbox.setChecked(True)
    assert window.output_selection() == []
    assert window.export_action.isEnabled()
    assert window.output_selection(fallback_current=True)[0].source == b.source_path
    a.include_checkbox.setChecked(False)
    assert window.export_action.isEnabled()


def test_duplicate_path_and_same_name_in_other_directory(qtbot, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(DocumentView, "_queue_all_renders", lambda self: None)
    window = MainWindow()
    qtbot.addWidget(window)
    a = ready_document(window, tmp_path / "one" / "report.pdf", 2)
    b = ready_document(window, tmp_path / "two" / "report.pdf", 3)
    window.load_pdf(a.source_path)
    assert window.tabs.count() == 2
    assert window.current_document() is a
    assert window.tabs.tabText(0) == window.tabs.tabText(1) == "report"
    assert window.tabs.tabToolTip(0) != window.tabs.tabToolTip(1)
    window.close_tab(window.tabs.indexOf(b))
    window.close_tab(window.tabs.indexOf(a))
    assert window.tabs.count() == 0
    assert not window.export_action.isEnabled()
    assert str(a.source_path) not in window.windowTitle()


def test_scroll_position_is_kept_per_document(qtbot, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(DocumentView, "_queue_all_renders", lambda self: None)
    window = MainWindow()
    qtbot.addWidget(window)
    a = ready_document(window, tmp_path / "a.pdf", 4)
    b = ready_document(window, tmp_path / "b.pdf", 4)
    window.show()
    window.tabs.setCurrentWidget(a)
    qtbot.wait(50)
    a.scroll_area.verticalScrollBar().setValue(120)
    window.tabs.setCurrentWidget(b)
    qtbot.wait(50)
    b.scroll_area.verticalScrollBar().setValue(230)
    window.tabs.setCurrentWidget(a)
    qtbot.wait(50)
    assert a.scroll_area.verticalScrollBar().value() == 120
    assert b.scroll_area.verticalScrollBar().value() == 230


def test_load_batch_preserves_order_and_successes(qtbot, monkeypatch, tmp_path) -> None:
    from PySide6.QtCore import QMimeData, QUrl

    monkeypatch.setattr(DocumentView, "_queue_all_renders", lambda self: None)
    errors = []
    monkeypatch.setattr(QMessageBox, "critical", lambda parent, title, text: errors.append(text))
    a, bad, b = [tmp_path / name for name in ("a.pdf", "bad.pdf", "b.pdf")]
    for path in (a, b):
        writer = PdfWriter()
        writer.add_blank_page(width=200, height=300)
        with path.open("wb") as stream:
            writer.write(stream)
    bad.write_text("invalid")
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *_args: ([str(a), str(bad), str(b)], ""))
    window = MainWindow()
    qtbot.addWidget(window)
    window.choose_pdf()
    qtbot.waitUntil(lambda: not window._load_batches, timeout=5_000)
    assert [doc.source_path for doc in window.ordered_documents()] == [a, b]
    assert window.current_document().source_path == b
    assert len(errors) == 1 and "bad.pdf" in errors[0]
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(a)), QUrl.fromLocalFile(str(b))])

    class Event:
        def mimeData(self):
            return mime

        def acceptProposedAction(self):
            pass

    assert window._dropped_paths(Event()) == [a, b]
    window.dropEvent(Event())
    assert window.tabs.count() == 2


def test_open_picker_uses_current_folder_or_documents(qtbot, monkeypatch, tmp_path):
    from PySide6.QtCore import QStandardPaths
    window = MainWindow()
    qtbot.addWidget(window)
    picked = []
    monkeypatch.setattr(window, '_choose_pdfs_in', picked.append)
    monkeypatch.setattr(QStandardPaths, 'writableLocation', lambda _location: str(tmp_path / 'Documents'))
    window.choose_pdf()
    assert picked[-1] == tmp_path / 'Documents'
    doc = window._new_document(tmp_path / 'PDFs' / 'chapter.pdf')
    window.choose_pdf()
    assert picked[-1] == doc.source_path.parent
    actions = window.toolbar.tool_actions()
    assert window.integration_action in window.preferences_menu.actions()
    assert window.integration_action.isCheckable()
    assert window.default_pdf_action.isCheckable()
    assert not window.integration_action.icon().isNull()


def test_drop_folder_opens_pdf_picker_at_that_folder(qtbot, monkeypatch, tmp_path):
    from PySide6.QtCore import QMimeData, QUrl

    directory = tmp_path / 'PDF 文件'
    directory.mkdir()
    pdf = directory / 'chapter.pdf'
    pdf.write_bytes(b'%PDF-1.7')
    window = MainWindow()
    qtbot.addWidget(window)
    picked, loaded = [], []
    def choose(_parent, _title, initial, _filter, *_args):
        picked.append(initial)
        return [str(pdf)], ''
    monkeypatch.setattr(QFileDialog, 'getOpenFileNames', choose)
    monkeypatch.setattr(window, 'load_pdfs', lambda paths: loaded.extend(paths))
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(directory))])
    class Event:
        accepted = False
        def mimeData(self): return mime
        def acceptProposedAction(self): self.accepted = True
        def ignore(self): self.accepted = False
    event = Event()
    window.dragEnterEvent(event)
    assert event.accepted
    window.dropEvent(event)
    assert event.accepted
    assert picked == [str(directory)]
    assert loaded == [pdf]


def test_previews_route_to_origin_and_closed_results_are_cleaned(qtbot, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(DocumentView, "_queue_all_renders", lambda self: None)
    window = MainWindow()
    qtbot.addWidget(window)
    a = ready_document(window, tmp_path / "a.pdf", 1)
    b = ready_document(window, tmp_path / "b.pdf", 1)
    image = QImage(20, 30, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.red)
    a.render_generation = 100
    window._render_documents[100] = a.document_id
    path = Path(window.preview_temp.name) / "g100-p0.png"
    image.save(str(path))
    window._handle_render_message({"type": "page", "generation": 100, "page": 0, "path": str(path)})
    assert a.page_cards[0].preview.pixmap().width() == 20
    assert b.page_cards[0].preview.pixmap().isNull()
    assert not path.exists()
    window.close_tab(window.tabs.indexOf(a))
    image.save(str(path))
    window._handle_render_message({"type": "page", "generation": 100, "page": 0, "path": str(path)})
    assert not path.exists()
    assert b.page_cards[0].preview.pixmap().isNull()


def test_multi_export_follows_tab_order_and_allows_view_switch(qtbot, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(DocumentView, "_queue_all_renders", lambda self: None)
    monkeypatch.setattr(QMessageBox, "information", lambda *_args: None)
    window = MainWindow()
    qtbot.addWidget(window)
    docs = []
    for name, widths in (("a", (200, 300)), ("b", (400, 500))):
        path = tmp_path / f"{name}.pdf"
        writer = PdfWriter()
        for width in widths:
            writer.add_blank_page(width=width, height=600)
        with path.open("wb") as stream:
            writer.write(stream)
        doc = ready_document(window, path, 2)
        doc.page_cards[0].checkbox.click()
        doc.page_cards[1].checkbox.click()
        doc.include_checkbox.setChecked(True)
        docs.append(doc)
    docs[1]._move_page(1, 0)
    window.tabs.tabBar().moveTab(1, 0)
    output = tmp_path / "merged.pdf"
    window._start_export(output)
    assert not docs[0].include_checkbox.isEnabled()
    assert not docs[1].page_cards[0].checkbox.isEnabled()
    assert not window.tabs.isMovable()
    window.close_tab(0)
    assert window.tabs.count() == 2
    window.tabs.setCurrentWidget(docs[0])
    qtbot.waitUntil(lambda: not window._export_running, timeout=5_000)
    assert [int(page.mediabox.width) for page in PdfReader(output).pages] == [500, 400, 200, 300]
    assert window.tabs.isMovable()
    window._start_export(tmp_path / "single.pdf", split=True)
    window.tabs.setCurrentWidget(docs[1])
    qtbot.waitUntil(lambda: not window._export_running, timeout=5_000)
    assert [int(PdfReader(tmp_path / f"single_{i:02d}.pdf").pages[0].mediabox.width)
            for i in range(1, 5)] == [500, 400, 200, 300]


def test_close_loading_document_ignores_delayed_result(qtbot, tmp_path) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    doc = window._new_document(tmp_path / "a.pdf")
    window.close_tab(0)
    window._pdf_loaded(doc.document_id, doc.source_path, 2)
    assert window.tabs.count() == 0
    assert not window.documents


def test_tab_shortcuts_cycle_current_order_from_toolbar_and_preview(qtbot, monkeypatch, tmp_path):
    monkeypatch.setattr(DocumentView, '_queue_all_renders', lambda self: None)
    window = MainWindow()
    qtbot.addWidget(window)
    docs = [ready_document(window, tmp_path / f'{name}.pdf', 1) for name in ('a', 'b', 'c')]
    window.tabs.tabBar().moveTab(2, 0)
    assert window.ordered_documents() == [docs[2], docs[0], docs[1]]
    window.show()
    window.activateWindow()
    window.tabs.setCurrentIndex(2)
    window.zoom_slider.setFocus()
    qtbot.waitUntil(window.isActiveWindow)
    qtbot.keySequence(window.zoom_slider, window.next_tab_action.shortcuts()[0])
    assert window.current_document() is docs[2]
    assert window.zoom_slider.value() == 100
    # Shift+Tab is delivered as Backtab on some platforms/keyboards.
    qtbot.keySequence(window.zoom_slider, window.previous_tab_action.shortcuts()[0])
    assert window.current_document() is docs[1]
    window.tabs.setCurrentIndex(0)
    checkbox = docs[2].page_cards[0].checkbox
    checkbox.setFocus()
    if QKeySequence('Ctrl+Tab') in window.next_tab_action.shortcuts():
        qtbot.keyClick(checkbox, Qt.Key.Key_Tab,
                      Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    else:
        qtbot.keySequence(checkbox, window.previous_tab_action.shortcuts()[0])
    assert window.current_document() is docs[1]
    checkbox = docs[1].page_cards[0].checkbox
    checkbox.setFocus()
    qtbot.keySequence(checkbox, window.next_tab_action.shortcuts()[0])
    assert window.current_document() is docs[2]
    assert not docs[2].selected_pages


def test_tab_cycle_with_zero_one_or_closed_tabs(qtbot, monkeypatch, tmp_path):
    monkeypatch.setattr(DocumentView, '_queue_all_renders', lambda self: None)
    window = MainWindow()
    qtbot.addWidget(window)
    window.next_tab_action.trigger()
    window.previous_tab_action.trigger()
    assert window.tabs.count() == 0
    first = ready_document(window, tmp_path / 'a.pdf', 1)
    window.next_tab_action.trigger()
    window.previous_tab_action.trigger()
    assert window.current_document() is first
    second = ready_document(window, tmp_path / 'b.pdf', 1)
    third = ready_document(window, tmp_path / 'c.pdf', 1)
    window.close_tab(window.tabs.indexOf(second))
    window.tabs.setCurrentWidget(third)
    window.next_tab_action.trigger()
    assert window.current_document() is first
    window.previous_tab_action.trigger()
    assert window.current_document() is third


def test_ctrl_shift_tab_from_toolbar_handles_tab_and_backtab(qtbot, monkeypatch, tmp_path):
    monkeypatch.setattr(DocumentView, '_queue_all_renders', lambda self: None)
    window = MainWindow()
    qtbot.addWidget(window)
    docs = [ready_document(window, tmp_path / f'{name}.pdf', 1) for name in ('a', 'b', 'c')]
    window.show()
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    for key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
        window.tabs.setCurrentIndex(0)
        window.zoom_slider.setFocus()
        qtbot.keyClick(window.zoom_slider, key,
                      Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
        assert window.current_document() is docs[-1], key
        qtbot.keyClick(window.zoom_slider, key,
                      Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
        assert window.current_document() is docs[1], key


def test_real_multi_file_previews_survive_rapid_switch_and_zoom(qtbot, tmp_path) -> None:
    paths = []
    for name, width in (("a", 180), ("b", 300)):
        path = tmp_path / f"{name}.pdf"
        writer = PdfWriter()
        writer.add_blank_page(width=width, height=400)
        with path.open("wb") as stream:
            writer.write(stream)
        paths.append(path)
    window = MainWindow()
    qtbot.addWidget(window)
    window.load_pdfs(paths)
    qtbot.waitUntil(lambda: all(doc.ready for doc in window.documents.values()), timeout=5_000)
    a, b = window.ordered_documents()
    # This exercises independent manual zoom values, not the initial Fit timer.
    b.set_zoom(100)
    window.tabs.setCurrentWidget(a)
    window.zoom_slider.setValue(200)
    window.zoom_slider.setValue(50)
    window.tabs.setCurrentWidget(b)
    qtbot.waitUntil(lambda: b.page_cards[0].preview.pixmap().width() == 400, timeout=10_000)
    assert a.page_cards[0].preview.pixmap().isNull()
    window.tabs.setCurrentWidget(a)
    qtbot.waitUntil(lambda: a.page_cards[0].preview.pixmap().width() == 120, timeout=10_000)
    assert a.zoom == 50 and b.zoom == 100
    assert a.render_generation != b.render_generation


def test_zoom_percentage_is_rounded_without_changing_actual_zoom(qtbot, monkeypatch):
    monkeypatch.setattr(DocumentView, '_queue_all_renders', lambda self: None)
    window = MainWindow()
    qtbot.addWidget(window)
    doc = ready_document(window, Path('sample.pdf'), 1)
    for zoom, expected in [(74.73, '75%'), (104.5, '105%'), (87.44, '87%')]:
        doc.zoom = zoom
        window._sync_controls()
        assert window.zoom_reset_action.text() == expected
        assert doc.zoom == zoom



def test_reading_toolbar_layout_and_floating_annotations_persistence(qtbot,monkeypatch):
    monkeypatch.setattr(DocumentView,'_queue_all_renders',lambda self:None)
    window = MainWindow();qtbot.addWidget(window);window.resize(1600,700);window.show()
    # The offscreen QMainWindow toolbar uses 32 px controls plus 4 px padding per side.
    assert window.toolbar.height() == 40 and not window.annotation_floating.isVisible()
    assert window.copy_text_action in window.toolbar.tool_actions()
    assert window.toolbar.widgetForAction(window.export_action) is not None
    assert window.language_action in window.preferences_menu.actions()
    assert window.theme_action in window.preferences_menu.actions()
    assert window.preferences_button.isVisible()
    assert window.save_as_action in window.toolbar.tool_actions()
    assert window.toolbar.widgetForAction(window.export_action).isVisible()
    ready_document(window,Path('one.pdf'),1)
    original_sizes = window.centralWidget().sizes()
    window.annotation_tools_action.setChecked(True)
    assert window.annotation_floating.isVisible()
    assert window.annotation_toolbar.orientation() == Qt.Orientation.Horizontal
    assert window.annotation_floating.width() > window.annotation_floating.height()
    assert window.annotation_floating.parentWidget() is window
    assert window.centralWidget().sizes() == original_sizes
    assert window.centralWidget().geometry().contains(window.annotation_floating.geometry())
    window.copy_text_action.setChecked(True)
    ready_document(window,Path('two.pdf'),1)
    assert window.annotation_floating.isVisible()
    window.annotation_tools_action.setChecked(False)
    assert not window.annotation_floating.isVisible() and window.copy_text_action.isChecked()
    second = MainWindow();qtbot.addWidget(second);second.show()
    assert not second.annotation_tools_action.isChecked()
    window.annotation_tools_action.setChecked(True)
    third = MainWindow();qtbot.addWidget(third);third.show()
    assert third.annotation_tools_action.isChecked() and third.annotation_floating.isVisible()


def test_page_output_group_does_not_clip_labels_when_resized(qtbot, monkeypatch):
    from PySide6.QtWidgets import QCheckBox

    monkeypatch.setattr(DocumentView, '_queue_all_renders', lambda self: None)
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    controls = window.odd_checkbox.parentWidget()
    groups = [
        [window.toolbar.widgetForAction(action) for action in actions]
        for actions in (
            (window.open_action, window.save_action, window.save_as_action, window.print_action),
            (window.search_action, window.bookmark_action, window.annotation_action, window.annotation_tools_action),
            (window.copy_text_action, window.region_ocr_action, window.extract_image_action),
            (window.export_action, window.split_action),
            (window.fit_action, window.trim_view_action, window.sync_views_action, window.fullscreen_action),
            (),
        )
    ]
    groups[-1].append(window.preferences_button)
    actions = window.toolbar.tool_actions()
    group_action = next(action for action in actions if window.toolbar._action_groups.get(action, (None,))[0] is window.export_action)
    index = actions.index(group_action)
    assert actions[index - 1].isSeparator()
    assert [window.toolbar._action_groups[action][0] for action in actions[index:index + 2]] == [window.export_action, window.split_action]
    assert actions[index + 2].isSeparator()
    for language in ('zh', 'en'):
        window.language_controller.set_mode(language)
        for width in (320, 520, 600, 710, 760, 850, 1150, 1600):
            window.resize(width, 600)
            qtbot.wait(5)
            for widgets in groups:
                assert len({widget.isVisible() for widget in widgets}) == 1, (language, width)
            if controls.isVisible():
                assert controls.width() >= controls.sizeHint().width()
                for checkbox in (window.odd_checkbox, window.even_checkbox):
                    assert checkbox.width() >= checkbox.sizeHint().width()
                    assert controls.rect().contains(checkbox.geometry())
                assert window.toolbar.rect().contains(controls.geometry())
            else:
                window.toolbar._populate_overflow()
                checkboxes = window.toolbar.overflow_menu.findChildren(QCheckBox)
                assert not checkboxes


def test_shortcut_tooltips_follow_bindings_and_language(qtbot, monkeypatch):
    from repdf.shortcut_hints import native_shortcuts

    monkeypatch.setattr(DocumentView, '_queue_all_renders', lambda self: None)
    window = MainWindow()
    qtbot.addWidget(window)
    window.resize(1600, 700)
    window.show()
    for mode in ('zh', 'en', 'zh', 'en'):
        window.language_controller.set_mode(mode)
        for action in (window.open_action, window.save_action, window.save_as_action,
                       window.print_action, window.search_action, window.zoom_reset_action):
            keys = native_shortcuts(action.shortcuts())
            assert keys and keys in action.toolTip()
            marker = '快捷鍵：' if mode == 'zh' else 'Shortcuts: '
            assert action.toolTip().count(marker) == 1
            button = window.zoom_display if action is window.zoom_reset_action else window.toolbar.widgetForAction(action)
            assert keys in button.toolTip()
            assert button.toolTip().count(marker) == 1
        assert native_shortcuts(window.zoom_in_action.shortcuts()) in window.zoom_reset_action.toolTip()
        assert native_shortcuts(window.zoom_out_action.shortcuts()) in window.zoom_reset_action.toolTip()
        assert 'F11' in window.single_action.toolTip()
        assert ('上次選擇' if mode == 'zh' else 'last selected') in window.single_action.toolTip()
    actions = window.toolbar.tool_actions()
    preferences = next(action for action, (menu, _) in window.toolbar._menu_buttons.items()
                       if menu is window.preferences_menu)
    assert window.zoom_reset_action not in actions
    order = (window.fit_action, preferences)
    assert [actions.index(action) for action in order] == sorted(actions.index(action) for action in order)
    changed_shortcut = QKeySequence('Ctrl+Alt+P')
    window.print_action.setShortcuts([changed_shortcut])
    expected = changed_shortcut.toString(QKeySequence.SequenceFormat.NativeText)
    assert expected in window.toolbar.widgetForAction(window.print_action).toolTip()
    assert window.print_action.toolTip().splitlines()[-1] == f'Shortcuts: {expected}'
