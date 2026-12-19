"""Page range selection shared by regular and fullscreen previews."""

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QLineEdit, QVBoxLayout

from repdf.printing import parse_page_range
from repdf.strings import tr, mnemonic as mn


class PageRangeDialog(QDialog):
    def __init__(self, parent, count):
        super().__init__(parent)
        self.count = count
        self.pages = set()
        self.setWindowTitle(tr('指定頁碼'))
        layout = QVBoxLayout(self)
        hint = QLabel(tr('輸入原始頁碼，例如 1,3,5-8；套用後取代本檔目前的勾選。'))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.range_edit = QLineEdit(self)
        range_label = QLabel(mn(tr('指定頁碼'), 'R'))
        range_label.setBuddy(self.range_edit)
        layout.addWidget(range_label)
        self.range_edit.setPlaceholderText('1,3,5-8')
        self.range_edit.setAccessibleName(tr('指定頁碼'))
        layout.addWidget(self.range_edit)
        self.error = QLabel(self)
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                       QDialogButtonBox.StandardButton.Cancel, self)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.range_edit.textChanged.connect(self.validate)
        self.validate()
        self.range_edit.setFocus()

    def validate(self):
        self.pages = set()
        try:
            self.pages = parse_page_range(self.range_edit.text(), self.count)
            self.error.clear()
        except ValueError as error:
            self.error.setText(str(error) if self.range_edit.text() else
                               tr('請輸入有效頁次，例如 1,3,5-8。'))
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(bool(self.pages))

    def accept(self):
        self.validate()
        if self.pages:
            super().accept()


def choose_page_range(document, parent):
    if not document.ready or document.owner._export_running:
        return
    dialog = PageRangeDialog(parent, document.page_count)
    if dialog.exec() == QDialog.DialogCode.Accepted and not document.owner._export_running:
        document.selected_pages = dialog.pages.copy()
        for card in document.page_cards:
            card.set_selected(card.page_index in document.selected_pages)
        document._selection_updated()
