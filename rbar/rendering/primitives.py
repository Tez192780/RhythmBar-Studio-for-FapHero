"""共享颜色、形状与矢量路径。"""

from __future__ import annotations

import math
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QPainterPath, QPolygonF


# --------------------------------------------------------------------- 小工具
def qc(value, alpha: float | None = None) -> QColor:
    """字符串颜色带缓存。

    注意：缓存里必须存「原色」——曾经把改过 alpha 的对象存回缓存，
    结果同一颜色后续再取时带着 0 alpha，画面上就是「只有描边的空心图形」
    （判定菱形空心就是这么来的）。所以每次都拷贝一份再改 alpha。
    """
    if isinstance(value, str):
        base = _COLOR_CACHE.get(value)
        if base is None:
            base = QColor(value)
            _COLOR_CACHE[value] = base
    elif isinstance(value, QColor):
        base = value
    else:
        base = QColor(value)
    c = QColor(base)
    if alpha is not None:
        c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c


_COLOR_CACHE: dict[str, QColor] = {}


def mix(a: QColor, b: QColor, k: float) -> QColor:
    k = max(0.0, min(1.0, k))
    return QColor(
        int(a.red() + (b.red() - a.red()) * k),
        int(a.green() + (b.green() - a.green()) * k),
        int(a.blue() + (b.blue() - a.blue()) * k),
        int(a.alpha() + (b.alpha() - a.alpha()) * k),
    )


WHITE = QColor(255, 255, 255)
BLACK = QColor(0, 0, 0)

SHAPE_SQUEEZE = {
    "diamond": 1.0, "square": 0.84, "circle": 0.92, "bar": 0.42,
    "triangle": 0.98, "star": 1.0, "cross": 0.96, "hexagon": 0.95,
}


def shape_path(cx: float, cy: float, r: float, shape: str) -> QPainterPath:
    """以 (cx,cy) 为中心、半径 r 的外形路径。"""
    p = QPainterPath()
    if shape == "square":
        s = r * SHAPE_SQUEEZE["square"]
        p.addRect(QRectF(cx - s, cy - s, s * 2, s * 2))
    elif shape == "circle":
        p.addEllipse(QPointF(cx, cy), r * SHAPE_SQUEEZE["circle"], r * SHAPE_SQUEEZE["circle"])
    elif shape == "bar":
        # 横向长条：宽 ≈ 2r，高 ≈ 0.84r（原来的实现画成了圆角小方块）
        bw = r * 2.0
        bh = r * SHAPE_SQUEEZE["bar"] * 2.0
        p.addRoundedRect(QRectF(cx - bw * 0.5, cy - bh * 0.5, bw, bh), bh * 0.5, bh * 0.5)
    elif shape == "triangle":
        p.addPolygon(QPolygonF([
            QPointF(cx, cy - r * 1.05),
            QPointF(cx + r * 1.00, cy + r * 0.82),
            QPointF(cx - r * 1.00, cy + r * 0.82),
        ]))
        p.closeSubpath()
    elif shape == "star":
        pts = []
        for i in range(10):
            rr = r if i % 2 == 0 else r * 0.44
            a = -math.pi / 2.0 + i * math.pi / 5.0
            pts.append(QPointF(cx + math.cos(a) * rr, cy + math.sin(a) * rr))
        p.addPolygon(QPolygonF(pts))
        p.closeSubpath()
    elif shape == "cross":
        arm, ext = r * 0.34, r
        p.addPolygon(QPolygonF([
            QPointF(cx - arm, cy - ext), QPointF(cx + arm, cy - ext),
            QPointF(cx + arm, cy - arm), QPointF(cx + ext, cy - arm),
            QPointF(cx + ext, cy + arm), QPointF(cx + arm, cy + arm),
            QPointF(cx + arm, cy + ext), QPointF(cx - arm, cy + ext),
            QPointF(cx - arm, cy + arm), QPointF(cx - ext, cy + arm),
            QPointF(cx - ext, cy - arm), QPointF(cx - arm, cy - arm),
        ]))
        p.closeSubpath()
    elif shape == "hexagon":
        pts = []
        for i in range(6):
            a = math.pi / 6.0 + i * math.pi / 3.0
            pts.append(QPointF(cx + math.cos(a) * r, cy + math.sin(a) * r))
        p.addPolygon(QPolygonF(pts))
        p.closeSubpath()
    else:  # diamond
        poly = QPolygonF(
            [QPointF(cx, cy - r), QPointF(cx + r, cy), QPointF(cx, cy + r), QPointF(cx - r, cy)]
        )
        p.addPolygon(poly)
        p.closeSubpath()
    return p


def shape_radius(r: float, shape: str) -> float:
    return r * SHAPE_SQUEEZE.get(shape, 1.0)
