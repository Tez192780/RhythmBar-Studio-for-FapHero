"""计算活动特效、震动位移与特效绘制。"""

from __future__ import annotations

import math
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush, QColor, QGradient, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF, QRadialGradient,
)
from .colors import paint_brush, parse_paint
from .primitives import WHITE, mix, qc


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

    def _draw_effects(self, p: QPainter, w: float, h: float, t_ms: float, effects=None,
                      *, behind_notes: bool = False) -> None:
        """扩散光带在音符下方，其余画面特效在最上层。"""
        if effects is None:
            effects = self._active_effects(t_ms)
        if not effects:
            return
        jx = self.judge_x(w)
        for _cue, spec, u in effects:
            kind = str(getattr(spec, "kind", "flash") or "flash")
            if (kind == "burst") != behind_notes:
                continue
            limit = 3.0 if kind == "burst" else 2.0
            strength = max(0.0, min(limit, float(getattr(spec, "intensity", 1.0))))
            if kind == "shake" or strength <= 0:
                continue
            value = spec.color or "#ffffff"
            bounds = QRectF(0, 0, w, h)
            if kind == "flash":
                a = min(1.0, u * 14.0) * (1.0 - u) ** 1.4 * 0.85 * strength
                if a > 0.003:
                    p.fillRect(bounds, paint_brush(value, bounds, t_ms, a))
                continue
            paint = parse_paint(value)
            if paint.kind == 'solid':
                color = paint.sample(0, t_ms)
                p.save()
                p.setOpacity(p.opacity() * color.alphaF())
                self._paint_effect(p, kind, w, h, jx, u, strength, color)
                p.restore()
            else:
                # Preserve the original falloff, then color only the effect's own pixels.
                mask = QImage(math.ceil(w), math.ceil(h), QImage.Format_ARGB32_Premultiplied)
                mask.fill(Qt.transparent)
                with QPainter(mask) as layer:
                    layer.setRenderHint(QPainter.Antialiasing)
                    self._paint_effect(layer, kind, w, h, jx, u, strength, WHITE)
                    layer.setCompositionMode(QPainter.CompositionMode_SourceIn)
                    layer.fillRect(bounds, paint_brush(value, bounds, t_ms))
                p.drawImage(QPointF(0, 0), mask)

    def _paint_effect(self, p: QPainter, kind: str, w: float, h: float, jx: float,
                      u: float, strength: float, color: QColor) -> None:
        if kind == "burst":
            self._draw_burst(p, w, h, jx, u, strength, color)
        elif kind == "glow":
            self._draw_glow(p, w, h, jx, u, strength, color)
        elif kind == "stripe":
            self._draw_stripe(p, w, h, u, strength, color)

    def _draw_burst(self, p: QPainter, w: float, h: float, jx: float,
                    u: float, strength: float, color: QColor) -> None:
        """从判定点亮起，外沿先行，内沿稍后追上，让中心重新透出。"""
        if strength <= 0 or w <= 0 or h <= 0:
            return
        note_height = self.content_h(h) * self.rs.note_size
        half = min(h * 0.42, max(h * 0.08, note_height * 0.80), w * 0.12)
        half *= 0.62 + 0.38 * min(1.0, u / 0.12)
        span = max(jx, w - jx)
        front = half + span * (1.0 - (1.0 - min(1.0, u / 0.54)) ** 1.6)
        tail = (span + half) * (max(0.0, u - 0.22) / 0.78) ** 1.25
        alpha = math.sqrt(strength) * min(1.0, (1.0 - u) / 0.24)
        highlight = mix(color, WHITE, 0.48)

        # 两个同心轮廓按奇偶规则镂空，透明导出时不擦除已有图层。
        band = QPainterPath()
        for extent in (front, tail):
            if extent <= 0:
                continue
            bevel = min(half, extent)
            shoulder = extent - bevel
            band.moveTo(-extent, 0)
            band.lineTo(-shoulder, -bevel)
            band.lineTo(shoulder, -bevel)
            band.lineTo(extent, 0)
            band.lineTo(shoulder, bevel)
            band.lineTo(-shoulder, bevel)
            band.closeSubpath()

        p.save()
        p.translate(jx, h * 0.5)
        if u < 0.22:
            radius = half * 1.85
            glow = QRadialGradient(QPointF(0, 0), radius)
            glow.setColorAt(0.0, qc(highlight, alpha * (1.0 - u / 0.22)))
            glow.setColorAt(1.0, qc(color, 0.0))
            p.fillRect(QRectF(-radius, -radius, 2 * radius, 2 * radius), glow)

        gradient = QLinearGradient(0, 0, front, 0)
        gradient.setSpread(QGradient.ReflectSpread)
        gradient.setColorAt(0.0, qc(color, 0.50 * alpha))
        gradient.setColorAt(0.72, qc(color, 0.86 * alpha))
        gradient.setColorAt(1.0, qc(highlight, 0.98 * alpha))
        p.fillPath(band, gradient)

        # 尖端的亮边先划过，内侧再留一道逐渐消失的折线余光。
        p.setBrush(Qt.NoBrush)
        for tip, size, opacity in ((front, half, alpha),
                                   (tail * 0.76, min(half, tail * 0.55), alpha * 0.58)):
            if size <= 0:
                continue
            p.setPen(QPen(qc(highlight, opacity), half * 0.065, Qt.SolidLine, Qt.FlatCap, Qt.MiterJoin))
            for side in (-1, 1):
                edge = side * (tip - size)
                p.drawPolyline(QPolygonF([QPointF(edge, -size), QPointF(side * tip, 0),
                                          QPointF(edge, size)]))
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
