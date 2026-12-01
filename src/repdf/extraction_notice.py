"""Animated, nonmodal feedback for background image extraction."""

from PySide6.QtCore import QEvent, QRectF, Qt, QTimer
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QWidget

from repdf.strings import tr


class ExtractionNotice(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName('imageExtractionNotice')
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAccessibleName(tr('正在擷取圖形…'))
        self.angle = 0
        self.timer = QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self._advance)
        parent.installEventFilter(self)
        self._reposition()

    def _reposition(self):
        parent = self.parentWidget()
        width = min(360, max(1, parent.width() - 24))
        height = min(72, max(1, parent.height() - 16))
        self.setGeometry((parent.width() - width) // 2,
                         (parent.height() - height) // 2, width, height)

    def eventFilter(self, watched, event):
        if watched is self.parentWidget() and event.type() == QEvent.Type.Resize:
            self._reposition()
        return super().eventFilter(watched, event)

    def showEvent(self, event):
        self._reposition()
        self.raise_()
        self.timer.start()
        super().showEvent(event)

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def _advance(self):
        self.angle = (self.angle + 12) % 360
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        palette = self.palette()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(palette.highlight())
        painter.drawRoundedRect(QRectF(self.rect()), 12, 12)
        pen = QPen(palette.highlightedText().color(), 3)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawArc(QRectF(20, (self.height() - 28) / 2, 28, 28),
                        -self.angle * 16, 260 * 16)
        font = self.font()
        font.setPointSizeF(12)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(QRectF(64, 0, self.width() - 76, self.height()),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                         tr('正在擷取圖形…'))
