"""底板缓存、中轴线与节拍刻度。"""

from __future__ import annotations

import math
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QLinearGradient, QPainter, QPainterPath, QPen, QImage
from ..theme import PlateStyle
from .colors import parse_paint, paint_brush
from .primitives import qc, mix, WHITE, BLACK


class BackgroundLayer:
    # ------------------------------------------------------------ 横向中轴线
    def _axis_blockers(self, t_ms: float, w: float, h: float) -> list[tuple[float, float]]:
        """当前帧里会被 Beam 物体（音符 / 残影）占住的横向区间。

        中轴线提升到判定菱形之上时，用它把这些位置空出来：
        半透明的灰块不会再让底下的轴线「透」出来。
        """
        gs = self.th.ghost
        spans: list[tuple[float, float]] = []
        for n in self._visible(t_ms, w):
            if n.dur > 0:
                continue
            st = self.th.styles.get(n.type) or self.th.style(n.type)
            r = self.note_radius(h, st)
            x = self.note_x(n.t, t_ms, w, self.side_of(n))
            dt = t_ms - n.t
            ghosted = (dt >= 0.0 and dt >= float(getattr(gs, "delay_ms", 0.0))
                       and str(getattr(gs, "mode", "square")) != "off")
            rr = r * float(getattr(gs, "size", 0.82)) if ghosted else r
            pad = max(2.0, rr * 1.12)
            spans.append((x - pad, x + pad))
        spans.sort()
        merged: list[tuple[float, float]] = []
        for a, b in spans:
            if merged and a <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], b))
            else:
                merged.append((a, b))
        return merged

    def _draw_axis(self, p: QPainter, w: float, h: float, alpha_scale: float = 1.0,
                   skip: list[tuple[float, float]] | None = None) -> None:
        """基础设置里的横向中轴线：画在正中，两种判定区样式都生效。

        skip 给出需要空出来的横向区间（音符 / 残影所占位置）。
        """
        ax = self.th.axis
        if not getattr(ax, "enabled", False):
            return
        k = max(0.0, min(1.0, float(alpha_scale)))
        if k <= 0.002:
            return
        y = h * 0.5
        lw = max(0.0, float(getattr(ax, "width", 0.012)) * h)
        ow = max(0.0, float(getattr(ax, "outline_w", 0.0)) * h)
        spans: list[tuple[float, float]] = []
        cur = 0.0
        for a, b in (skip or []):
            if b <= cur or a >= w:
                continue
            if a > cur:
                spans.append((cur, min(a, w)))
            cur = max(cur, min(b, w))
        if cur < w:
            spans.append((cur, w))
        if not spans:
            return
        bounds = QRectF(0, y - lw * 0.5 - ow, w, lw + 2 * ow)
        if ow > 0.05:
            # 描边画成「线宽 + 两侧各 ow」，否则会被主线完全盖住
            pen = QPen(paint_brush(ax.outline_color, bounds, self.frame_ms,
                          max(0.0, min(1.0, float(getattr(ax, "outline_alpha", 0.6)))) * k),
                       lw + ow * 2.0)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            for x0, x1 in spans:
                if x1 - x0 > 0.5:
                    p.drawLine(QPointF(x0, y), QPointF(x1, y))
        if lw <= 0.05:
            return
        pen = QPen(paint_brush(ax.color, bounds, self.frame_ms,
                      max(0.0, min(1.0, float(getattr(ax, "alpha", 0.2)))) * k), lw)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        for x0, x1 in spans:
            if x1 - x0 > 0.5:
                p.drawLine(QPointF(x0, y), QPointF(x1, y))

    # ----------------------------------------------------------------- 底板
    def _plate_pixmap(self, w: float, h: float, dpr: float):
        """静态底板可跨帧复用，动态底板按播放位置失效。"""
        pl: PlateStyle = self.th.plate
        key = (
            self.frame_ms if parse_paint(pl.color).seconds else None,
            round(w, 3), round(h, 3), round(dpr, 3), pl.mode, pl.color, round(pl.alpha, 4),
            round(pl.top_light, 4), round(pl.bottom_shade, 4), round(pl.radius, 4),
            round(pl.margin, 4), round(pl.edge_line, 4), round(pl.shadow, 4),
        )
        if key == self._plate_key and self._plate_pm is not None:
            return self._plate_pm

        pw = max(1, int(math.ceil(w * dpr)))
        ph = max(1, int(math.ceil(h * dpr)))
        pm = QImage(pw, ph, QImage.Format_ARGB32_Premultiplied)
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, True)
        self._paint_plate(p, w, h)
        p.end()
        self._plate_key, self._plate_pm = key, pm
        return pm

    def _draw_plate(self, p: QPainter, w: float, h: float) -> None:
        try:
            dpr = float(p.device().devicePixelRatio())
        except Exception:
            dpr = 1.0
        p.drawImage(0, 0, self._plate_pixmap(w, h, max(0.5, dpr)))

    def _paint_plate(self, p: QPainter, w: float, h: float) -> None:
        pl: PlateStyle = self.th.plate
        m = max(0.0, float(pl.margin)) * h
        rect = QRectF(m, m, max(1.0, w - 2 * m), max(1.0, h - 2 * m))
        r = max(0.0, float(pl.radius)) * rect.height()
        path = QPainterPath()
        path.addRoundedRect(rect, r, r)

        a = max(0.0, min(1.0, float(pl.alpha)))
        fill = paint_brush(pl.color, rect, self.frame_ms, a)
        g = QLinearGradient(0.0, rect.top(), 0.0, rect.bottom())
        if fill.gradient() is None:
            base = fill.color()
            g.setColorAt(0.0, qc(mix(base, WHITE, pl.top_light), base.alphaF()))
            g.setColorAt(0.45, base)
            g.setColorAt(1.0, qc(mix(base, BLACK, pl.bottom_shade), base.alphaF()))
            p.fillPath(path, g)
        else:
            p.fillPath(path, fill)
            g.setColorAt(0.0, qc(WHITE, pl.top_light))
            g.setColorAt(0.45, qc(WHITE, 0))
            g.setColorAt(1.0, qc(BLACK, pl.bottom_shade))
            p.setCompositionMode(QPainter.CompositionMode_SourceAtop)
            p.fillPath(path, g)
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)

        if pl.edge_line > 0:
            pen = QPen(qc(WHITE, pl.edge_line * 0.9))
            pen.setWidthF(max(1.0, h * 0.012))
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            inset = pen.widthF() * 0.5
            p.drawLine(
                QPointF(rect.left() + r, rect.top() + inset),
                QPointF(rect.right() - r, rect.top() + inset),
            )
            pen2 = QPen(qc(BLACK, pl.edge_line))
            pen2.setWidthF(pen.widthF())
            p.setPen(pen2)
            p.drawLine(
                QPointF(rect.left() + r, rect.bottom() - inset),
                QPointF(rect.right() - r, rect.bottom() - inset),
            )

        if pl.shadow > 0:
            p.setBrush(Qt.NoBrush)
            for i in range(4):
                k = (i + 1) / 4.0
                pen = QPen(qc(BLACK, pl.shadow * 0.22 * (1.0 - k)))
                pen.setWidthF(h * 0.05 * k)
                p.setPen(pen)
                p.drawPath(path)

    # ----------------------------------------------------------------- 刻度
    def _draw_ticks(self, p: QPainter, w: float, h: float, t_ms: float) -> None:
        speed = self.speed(w)
        half = max(w * self.rs.judge_ratio, w * (1 - self.rs.judge_ratio))
        t0 = t_ms - (half / speed) * 1000.0 - 50
        t1 = t_ms + (half / speed) * 1000.0 + 50
        alpha = max(0.0, min(1.0, float(self.rs.tick_alpha)))
        if alpha <= 0:
            return
        pen = QPen(qc(WHITE, alpha))
        pen.setWidthF(max(1.0, h * 0.014))
        p.setPen(pen)
        top = h * 0.06
        bot = h * 0.94
        major = self.rs.ticks == "bar"
        if not self.p.audio_clips:
            tm = self.p.chart.timemap
            for t in tm.grid_lines(t0, t1, 1.0 if major else 4.0):
                b = tm.beat(t)
                is_bar = abs(b - round(b / 4.0) * 4.0) < 1e-6
                if major and not is_bar:
                    continue
                for side in (1, -1):
                    x = self.note_x(t, t_ms, w, side, post=False)
                    if -4 <= x <= w + 4:
                        ln = (bot - top) * (0.5 if is_bar else 0.28)
                        cy = h * 0.5
                        p.drawLine(QPointF(x, cy - ln / 2), QPointF(x, cy + ln / 2))
            return
        for clip in self.p.audio_clips:
            lo = max(t0, clip.offset_ms)
            hi = min(t1, clip.end_ms())
            if hi <= lo:
                continue
            tm = clip.timemap
            s0 = clip.timeline_to_source(lo)
            s1 = clip.timeline_to_source(hi)
            for src in tm.grid_lines(s0, s1, 1.0 if major else 4.0):
                t = clip.source_to_timeline(src)
                b = tm.beat(src)
                is_bar = abs(b - round(b / 4.0) * 4.0) < 1e-6
                if major and not is_bar:
                    continue
                for side in (1, -1):
                    x = self.note_x(t, t_ms, w, side, post=False)
                    if -4 <= x <= w + 4:
                        ln = (bot - top) * (0.5 if is_bar else 0.28)
                        cy = h * 0.5
                        p.drawLine(QPointF(x, cy - ln / 2), QPointF(x, cy + ln / 2))
