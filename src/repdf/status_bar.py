"""Status content aligned with the document workspace's outer margins."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QStatusBar, QStyle, QStyleOption, QWidget


class WorkspaceStatusBar(QStatusBar):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizeGripEnabled(False)
        self.setContentsMargins(12, 0, 12, 0)

    def paintEvent(self, event):
        # QStatusBar paints temporary messages at a hard-coded x=6, ignoring
        # contents margins. Keep its message/timer behavior but paint within
        # our inset content area. Status items have no frames in RePDF's theme.
        painter = QPainter(self)
        option = QStyleOption()
        option.initFrom(self)
        self.style().drawPrimitive(QStyle.PrimitiveElement.PE_PanelStatusBar, option, painter, self)
        message = self.currentMessage()
        if not message:
            return
        rect = self.contentsRect()
        for widget in self.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly):
            if widget.isVisible():
                if self.isRightToLeft():
                    rect.setLeft(max(rect.left(), widget.geometry().right() + 6))
                else:
                    rect.setRight(min(rect.right(), widget.x() - 6))
        painter.setPen(self.palette().windowText().color())
        painter.drawText(rect, Qt.AlignmentFlag.AlignLeading | Qt.AlignmentFlag.AlignVCenter
                         | Qt.TextFlag.TextSingleLine, message)
