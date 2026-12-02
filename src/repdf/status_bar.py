"""Status content aligned with the document workspace's outer margins."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QFrame, QSlider, QStatusBar, QStyle, QStyleOption, QWidget


def create_status_separator():
    separator = QFrame()
    separator.setObjectName('statusControlSeparator')
    separator.setFrameShape(QFrame.Shape.VLine)
    separator.setFrameShadow(QFrame.Shadow.Plain)
    separator.setFixedSize(1, 16)
    return separator


class StatusZoomSlider(QSlider):
    """Prefer the full slider width, while allowing narrow status bars."""

    def sizeHint(self):
        size = super().sizeHint()
        size.setWidth(150)
        return size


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
