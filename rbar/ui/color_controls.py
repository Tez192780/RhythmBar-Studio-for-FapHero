"""Interactive swatches, HSV controls and gradient stops shared by the color editor."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QPushButton, QWidget

from ..rendering.colors import Paint, paint_brush


def checker(p: QPainter, rect: QRectF) -> None:
    tile = QPixmap(12, 12)
    tile.fill(QColor('#343c48'))
    with QPainter(tile) as pattern:
        pattern.fillRect(0, 0, 6, 6, QColor('#535e6c'))
        pattern.fillRect(6, 6, 6, 6, QColor('#535e6c'))
    p.fillRect(rect, QBrush(tile))


class Swatch(QPushButton):
    def __init__(self, value: str, parent=None):
        super().__init__(parent)
        self.value = value
        self.time_ms = 0
        self.setAutoDefault(False)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(30, 25)

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
            path = QPainterPath()
            path.addRoundedRect(rect, 5, 5)
            p.setClipPath(path)
            checker(p, rect)
            p.fillRect(rect, paint_brush(self.value, rect, self.time_ms))
            p.setClipping(False)
            active = self.underMouse() or self.hasFocus()
            p.setPen(QPen(QColor('#f2f8ff' if active else '#6692a6bc'), 2 if active else 1))
            p.drawPath(path)
            if not self.isEnabled():
                p.fillPath(path, QColor(23, 27, 34, 175))


class ColorField(QWidget):
    """Horizontal saturation and vertical value, or a single channel rail."""
    edited = Signal(float, float)

    def __init__(self, channel: str):
        super().__init__()
        self.channel = channel
        self.hue, self.sat, self.val, self.alpha = 0, 1.0, 1.0, 1.0
        self.setCursor(Qt.CrossCursor if channel == 'sv' else Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumWidth(256)
        if channel == 'sv':
            self.setMinimumHeight(175)
        else:
            self.setFixedHeight(22)

    def _bounds(self):
        return QRectF(self.rect()).adjusted(7, 4, -7, -4)

    def paintEvent(self, event):
        box = self._bounds()
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            path = QPainterPath()
            path.addRoundedRect(box, 5, 5)
            p.setClipPath(path)
            gradient = QLinearGradient(box.topLeft(), box.topRight())
            if self.channel == 'sv':
                gradient.setColorAt(0, Qt.white)
                gradient.setColorAt(1, QColor.fromHsv(self.hue, 255, 255))
                p.fillRect(box, gradient)
                gradient = QLinearGradient(box.topLeft(), box.bottomLeft())
                gradient.setColorAt(0, QColor(0, 0, 0, 0))
                gradient.setColorAt(1, Qt.black)
                x, y = self.sat, 1 - self.val
            elif self.channel == 'hue':
                for i in range(7):
                    gradient.setColorAt(i / 6, QColor.fromHsv(i * 60 % 360, 255, 255))
                x, y = self.hue / 359, 0.5
            else:
                checker(p, box)
                for opacity in (0, 1):
                    gradient.setColorAt(opacity, QColor.fromHsvF(self.hue / 360, self.sat, self.val, opacity))
                x, y = self.alpha, 0.5
            p.fillRect(box, gradient)
            p.setClipping(False)
            point = QPointF(box.left() + x * box.width(), box.top() + y * box.height())
            p.setPen(QPen(QColor(0, 0, 0, 175), 4))
            p.drawEllipse(point, 6, 6)
            p.setPen(QPen(QColor('#90d6ff') if self.hasFocus() else Qt.white, 2))
            p.drawEllipse(point, 6, 6)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.mouseMoveEvent(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.LeftButton:
            box = self._bounds()
            x = (event.position().x() - box.left()) / box.width()
            y = (event.position().y() - box.top()) / box.height()
            self.edited.emit(max(0, min(1, x)), max(0, min(1, 1 - y)))

    def keyPressEvent(self, event):
        delta = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0), Qt.Key_Down: (0, -1), Qt.Key_Up: (0, 1)}
        if event.key() not in delta:
            return super().keyPressEvent(event)
        dx, dy = delta[event.key()]
        step = 10 if event.modifiers() & Qt.ShiftModifier else 1
        if self.channel == 'sv':
            x, y = self.sat + dx * step / 100, self.val + dy * step / 100
        elif self.channel == 'hue':
            x, y = (self.hue + (dx + dy) * step) / 359, 0
        else:
            x, y = self.alpha + (dx + dy) * step / 100, 0
        self.edited.emit(max(0, min(1, x)), max(0, min(1, y)))


class StopBar(QWidget):
    selected = Signal(int)
    inserted = Signal(int)
    moved = Signal(int)
    removed = Signal()

    def __init__(self):
        super().__init__()
        self.stops = ()
        self.index = 0
        self.setFixedHeight(48)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)

    def _position(self, event):
        return round(1000 * (event.position().x() - 10) / (self.width() - 20))

    def paintEvent(self, event):
        if not self.stops:
            return
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            rect = QRectF(10, 3, self.width() - 20, 25)
            checker(p, rect)
            p.fillRect(rect, paint_brush(Paint('linear', self.stops).encode(), rect))
            for i, (pos, value) in enumerate(self.stops):
                x = rect.left() + pos / 1000 * rect.width()
                p.setPen(QPen(QColor('#fff') if i == self.index else QColor('#929dad'), 2))
                p.setBrush(QColor(value))
                p.drawRoundedRect(QRectF(x - 6, 23, 12, 16), 3, 3)
                if i == self.index:
                    p.setPen(QPen(QColor('#71cfff'), 2))
                    p.drawLine(QPointF(x - 6, 44), QPointF(x + 6, 44))

    def mousePressEvent(self, event):
        pos = self._position(event)
        nearest = min(range(len(self.stops)), key=lambda i: abs(self.stops[i][0] - pos))
        if abs(self.stops[nearest][0] - pos) * (self.width() - 20) <= 8500:
            self.selected.emit(nearest)
            if event.button() == Qt.RightButton:
                self.removed.emit()
        elif event.button() == Qt.LeftButton and 0 < pos < 1000:
            self.inserted.emit(pos)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.LeftButton:
            self.moved.emit(self._position(event))

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.removed.emit()
        elif event.key() in (Qt.Key_Left, Qt.Key_Right):
            delta = 10 if event.key() == Qt.Key_Right else -10
            self.moved.emit(self.stops[self.index][0] + delta)
        else:
            super().keyPressEvent(event)
