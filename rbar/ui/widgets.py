"""侧栏面板共享的控件和布局辅助函数。"""

from __future__ import annotations

import os
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QColorDialog, QDoubleSpinBox, QFrame, QHBoxLayout, QPushButton, QScrollArea, QSlider,
    QWidget,
)
from ..i18n import tr


class FloatSlider(QWidget):
    """滑块 + 数字输入，既能拖也能精确输入。"""

    valueChanged = Signal(float)

    def __init__(self, minv: float, maxv: float, value: float, step: float = 0.01,
                 decimals: int = 2, suffix: str = "", parent=None):
        super().__init__(parent)
        self._min, self._max, self._step = float(minv), float(maxv), float(step)
        self._decimals = decimals
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 1000)
        self.spin = QDoubleSpinBox()
        self.spin.setRange(minv, maxv)
        self.spin.setSingleStep(step)
        self.spin.setDecimals(decimals)
        self.spin.setSuffix(suffix)
        self.spin.setFixedWidth(84)
        lay.addWidget(self.slider, 1)
        lay.addWidget(self.spin)
        self.slider.valueChanged.connect(self._from_slider)
        self.spin.valueChanged.connect(self._from_spin)
        self.setValue(value)

    def _to_slider(self, v: float) -> int:
        if self._max <= self._min:
            return 0
        return int(round((v - self._min) / (self._max - self._min) * 1000))

    def _from_slider(self, v: int) -> None:
        val = self._min + (self._max - self._min) * v / 1000.0
        self.spin.blockSignals(True)
        self.spin.setValue(val)
        self.spin.blockSignals(False)
        self.valueChanged.emit(self.value())

    def _from_spin(self, v: float) -> None:
        self.slider.blockSignals(True)
        self.slider.setValue(self._to_slider(v))
        self.slider.blockSignals(False)
        self.valueChanged.emit(self.value())

    def value(self) -> float:
        return float(self.spin.value())

    def setValue(self, v: float) -> None:
        self.spin.blockSignals(True)
        self.slider.blockSignals(True)
        self.spin.setValue(float(v))
        self.slider.setValue(self._to_slider(float(v)))
        self.spin.blockSignals(False)
        self.slider.blockSignals(False)

class ColorButton(QPushButton):
    colorChanged = Signal(str)

    def __init__(self, color: str = "#ffffff", parent=None):
        super().__init__(parent)
        self._color = color
        self.setFixedSize(QSize(58, 22))
        self.clicked.connect(self._pick)
        self._apply()

    def _apply(self) -> None:
        self.setStyleSheet(
            f"QPushButton{{background:{self._color};border:1px solid #555;border-radius:3px;}}"
            f"QPushButton:hover{{border:2px solid #8ab4f8;}}"
        )
        self.setToolTip(self._color)

    def color(self) -> str:
        return self._color

    def setColor(self, c: str) -> None:
        self._color = str(c)
        self._apply()

    def _pick(self) -> None:
        c = QColorDialog.getColor(QColor(self._color), self, tr("选择颜色"))
        if c.isValid():
            self.setColor(c.name())
            self.colorChanged.emit(self._color)

def _skin_label(image: str) -> str:
    """把皮肤路径或 data URI 转成适合显示在标签里的短文字。"""
    if not image:
        return tr("未设置")
    if image.startswith("data:"):
        # 只显示 MIME 类型和大小，不把几千字符的 base64 倾泻到 UI 里
        try:
            mime = image.split(";")[0].split(":")[1]   # e.g. image/png
            kb = len(image) * 3 // 4 // 1024           # base64 → 原始大小估算
            return f"[{mime}  ~{kb} KB]"
        except Exception:
            return "[嵌入图像]"
    return os.path.basename(image)


def _scroll(inner: QWidget) -> QScrollArea:
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setFrameShape(QFrame.NoFrame)
    sa.setWidget(inner)
    return sa

def _row(*widgets) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(6)
    for x in widgets:
        lay.addWidget(x)
    return w


def _clear_layout(lay) -> None:
    """清空布局里的所有控件（特效面板每次重建列表用）。"""
    while lay.count():
        it = lay.takeAt(0)
        w = it.widget()
        if w is not None:
            w.setParent(None)
            w.deleteLater()
        sub = it.layout()
        if sub is not None:
            _clear_layout(sub)
