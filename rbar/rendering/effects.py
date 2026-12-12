"""计算活动特效、震动位移与特效绘制。"""

from __future__ import annotations

import math
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPolygonF, QRadialGradient
from .primitives import qc


class EffectLayer:
    # ----------------------------------------------------------------- 特效
    def _active_effects(self, t_ms: float):
        """当前时刻正在播放的特效：[(cue, spec, u)]，u 是 0..1 的进度。"""
        out = []
        for cue in self.p.visible_effects(t_ms):
            dt = float(t_ms) - float(cue.t)
            if dt < 0:
                continue
            for spec in getattr(cue, "specs", None) or []:
                dur = max(1.0, float(getattr(spec, "dur_ms", 200.0)))
                if dt < dur:
                    out.append((cue, spec, max(0.0, min(1.0, dt / dur))))
        return out

    def _shake_offset(self, t_ms: float, effects=None) -> tuple[float, float]:
        """画面震动的整体位移；多条震动叠加。"""
        dx = dy = 0.0
        for _cue, spec, u in (self._active_effects(t_ms) if effects is None else effects):
            if getattr(spec, "kind", "") != "shake":
                continue
            amp = max(0.0, min(2.0, float(getattr(spec, "intensity", 1.0))))
            env = (1.0 - u) ** 2
            phase = u * math.pi * 2.0 * 7.0
            dx += math.sin(phase) * 0.012 * amp * env
            dy += math.cos(phase * 1.7) * 0.020 * amp * env
        return dx, dy

    def _draw_effects(self, p: QPainter, w: float, h: float, t_ms: float, effects=None) -> None:
        """把当前时刻的特效画在整条带之上。"""
        if effects is None:
            effects = self._active_effects(t_ms)
        if not effects:
            return
        jx = self.judge_x(w)
        for _cue, spec, u in effects:
            kind = str(getattr(spec, "kind", "flash") or "flash")
            strength = max(0.0, min(2.0, float(getattr(spec, "intensity", 1.0))))
            color = qc(str(getattr(spec, "color", "#ffffff") or "#ffffff"))
            if kind == "flash":
                a = min(1.0, u * 14.0) * (1.0 - u) ** 1.4 * 0.85 * strength
                if a > 0.003:
                    p.fillRect(QRectF(0, 0, w, h), qc(color.name(), min(1.0, a)))
            elif kind == "burst":
                self._draw_burst(p, w, h, jx, u, strength, color)
            elif kind == "glow":
                self._draw_glow(p, w, h, jx, u, strength, color)
            elif kind == "stripe":
                self._draw_stripe(p, w, h, u, strength, color)

    def _draw_burst(self, p: QPainter, w: float, h: float, jx: float,
                    u: float, strength: float, color: QColor) -> None:
        """判定点向两侧扩散的白色六边形（参考视频里的「刷」一下）。"""
        k = 1.0 - (1.0 - u) ** 3            # 先快后慢
        alpha = (1.0 - u) ** 1.2 * 0.92 * min(1.0, strength)
        if alpha <= 0.004:
            return
        reach = (w * 0.62) * k              # 从判定点向两侧铺开的宽度
        tip = h * 0.55 * (0.4 + 0.6 * k)    # 尖端高度
        x0 = max(-w * 0.2, jx - reach)
        x1 = min(w * 1.2, jx + reach)
        poly = QPolygonF([
            QPointF(x0 - tip, h * 0.5),
            QPointF(x0, 0.0),
            QPointF(x1, 0.0),
            QPointF(x1 + tip, h * 0.5),
            QPointF(x1, h),
            QPointF(x0, h),
        ])
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(qc(color.name(), min(1.0, alpha))))
        p.drawPolygon(poly)
        # 判定点同时闪白
        r = self.note_radius(h, self.th.style(self.th.active_rows()[0]
                                              if self.th.active_rows() else "cyan"))
        p.setBrush(QBrush(qc("#ffffff", min(1.0, alpha))))
        p.drawEllipse(QPointF(jx, h * 0.5), r * 1.4, r * 1.4)
        p.restore()

    def _draw_glow(self, p: QPainter, w: float, h: float, jx: float,
                   u: float, strength: float, color: QColor) -> None:
        """判定点周围的柔光脉冲。"""
        env = math.sin(math.pi * min(1.0, u)) ** 0.7
        alpha = 0.42 * env * min(1.0, strength)
        if alpha <= 0.004:
            return
        radius = h * (1.6 + 1.2 * u)
        grad = QRadialGradient(QPointF(jx, h * 0.5), max(1.0, radius))
        grad.setColorAt(0.0, qc(color.name(), min(1.0, alpha)))
        grad.setColorAt(0.55, qc(color.name(), min(1.0, alpha * 0.35)))
        grad.setColorAt(1.0, qc(color.name(), 0.0))
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(grad))
        p.drawRect(QRectF(0, 0, w, h))
        p.restore()

    def _draw_stripe(self, p: QPainter, w: float, h: float,
                     u: float, strength: float, color: QColor) -> None:
        """一条从左扫到右的斜向光带。"""
        env = math.sin(math.pi * min(1.0, u)) ** 0.8
        alpha = 0.55 * env * min(1.0, strength)
        if alpha <= 0.004:
            return
        band = max(6.0, h * 0.5)
        cx = -band * 2 + (w + band * 4) * u
        grad = QLinearGradient(cx - band, 0, cx + band, 0)
        grad.setColorAt(0.0, qc(color.name(), 0.0))
        grad.setColorAt(0.5, qc(color.name(), min(1.0, alpha)))
        grad.setColorAt(1.0, qc(color.name(), 0.0))
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(grad))
        p.drawRect(QRectF(0, 0, w, h))
        p.restore()
