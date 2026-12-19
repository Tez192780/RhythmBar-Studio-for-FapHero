"""动态音符、选择与播放位置绘制。"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QPolygonF
from ...i18n import tr, trf
from ...rendering.colors import paint_brush, parse_paint
from .constants import GUTTER, BPM_H, RULER_H, FX_H, NOTE_W, PLAYHEAD, SEL, LOOP, RANGE_C


class OverlayPainting:
    def _draw_effect_cues(self, p: QPainter, w: int) -> None:
        # 特效点是可拖动的前景；改变起点或时长不应重建整条波形缓存。
        top, height = self._fx_top(), self._fx_h()
        cues = self.doc.project.effects
        state = self.doc.state
        p.save()
        p.setClipRect(QRectF(GUTTER, top, max(0, w - GUTTER), height))
        p.setFont(self._small)
        if not cues:
            p.setPen(QColor("#8b809c"))
            p.drawText(QRectF(GUTTER + 12, top, w - GUTTER - 20, height), Qt.AlignVCenter | Qt.AlignLeft,
                       tr("特效轨：双击这里添加一个特效点"))
        lanes = self._fx_lanes()
        colors = ("#b59afa", "#63d6e8", "#f099c7", "#8edca5", "#95b9ff")
        for row, items in enumerate(lanes[self._fx_offset:self._fx_offset + self._fx_capacity()]):
            y = top + row * FX_H
            cy = y + FX_H / 2
            for column, (i, j) in enumerate(items):
                cue = cues[i]
                spec = cue.specs[j]
                x, end = self.ms_to_x(cue.t), self.ms_to_x(cue.t + spec.dur_ms)
                if end < GUTTER - 6 or x > w + 8:
                    continue
                active = i == state.selected_effect and j == state.selected_spec
                color = QColor("#ffd166" if active else colors[(row + self._fx_offset) % len(colors)])
                fill = QColor(color)
                fill.setAlpha(62 if active else 34)
                p.fillRect(QRectF(x, y + 2, end - x, FX_H - 4), fill)
                p.fillRect(QRectF(x, y + FX_H - 6, end - x, 3), color)
                p.fillRect(QRectF(end - 2, y + FX_H - 14, 4, 12), color)
                rr = 6 if active else 5
                p.setPen(QPen(QColor("#ffffff") if active else color.lighter(120), 1.2))
                p.setBrush(color)
                p.drawPolygon(QPolygonF([QPointF(x, cy - rr), QPointF(x + rr, cy),
                                         QPointF(x, cy + rr), QPointF(x - rr, cy)]))
                label = tr(spec.label())
                next_x = w
                if column + 1 < len(items):
                    next_x = self.ms_to_x(cues[items[column + 1][0]].t) - 8
                text_x = x + rr + 4
                if end - text_x < p.fontMetrics().horizontalAdvance(label) + 4:
                    text_x = end + 5
                p.setPen(QColor("#fff0c3") if active else color.lighter(117))
                p.drawText(QRectF(text_x, y, max(0, next_x - text_x), FX_H - 5),
                           Qt.AlignVCenter | Qt.AlignLeft, label)
        p.restore()

    def _style_cache(self, key: str):
        """按类型缓存 QBrush/QPen —— 逐音符 new 对象是最大的开销来源。"""
        c = self._pens.get(key)
        if c is None:
            st = self.doc.project.theme.style(key)
            col = paint_brush(st.color, QRectF(0, 0, 1, 1), self._pos_ms, object_bounds=True)
            outline = QColor("#0b0d10")
            pen = QPen(outline, 1.4)
            pen.setJoinStyle(Qt.RoundJoin)
            bar = paint_brush(st.color, QRectF(0, 0, 1, 1), self._pos_ms, 150 / 255, object_bounds=True)
            sel_pen = QPen(SEL, 2.0)
            c = (col, pen, bar, sel_pen, QColor(255, 255, 255, 120))
            self._pens[key] = c
        return c

    def _draw_notes(self, p: QPainter, w: int) -> None:
        st = self.doc.state
        chart = self.doc.project.chart
        t0v, ppm = st.view_t0, st.px_per_ms
        x_lo, x_hi = GUTTER - 14.0, w + 14.0
        # 只取真正落在屏幕上的音符（时间->像素单调，直接换算窗口）
        t_lo = t0v + (x_lo - GUTTER) / ppm - chart.max_dur - 40.0
        t_hi = t0v + (x_hi - GUTTER) / ppm + 40.0
        vis = [n for n in chart.in_range(t_lo, t_hi) if self._note_visible(n)]
        if not vis:
            return
        styles = self.doc.project.theme.styles
        sig = tuple((k, s.color, s.outline, self._pos_ms if parse_paint(s.color).seconds else 0)
                    for k, s in styles.items())
        if sig != self._pens_sig:
            self._pens.clear()
            self._pens_sig = sig
        rows = self.rows()
        row_index = {k: i for i, k in enumerate(rows)}
        rh = self._row_h()
        half = rh * 0.5
        rows_top = self._rows_top()
        sel = self.doc.selection
        n_sel = len(sel)
        hover = self._hover
        NH = NOTE_W * 0.5
        p.setRenderHint(QPainter.Antialiasing, True)
        for n in vis:
            x = GUTTER + (n.t - t0v) * ppm
            x2 = GUTTER + (n.end - t0v) * ppm
            if n.dur > 0:
                if x2 < x_lo or x > x_hi:
                    continue
            elif x < x_lo or x > x_hi:
                continue
            c = self._pens.get(n.type)
            if c is None:
                if n.type not in styles:
                    continue
                c = self._style_cache(n.type)
            br_fill, pen_out, br_bar, sel_pen, hov_pen = c
            y = rows_top + row_index.get(n.type, n.lane) * rh + half
            if n.dur > 0:
                p.setPen(Qt.NoPen)
                p.setBrush(br_bar)
                p.drawRoundedRect(QRectF(x, y - 5.0, max(2.0, x2 - x), 10.0), 4.0, 4.0)
            rect = QRectF(x - NH, y - 7.0, NOTE_W, 14.0)
            p.setPen(pen_out)
            p.setBrush(br_fill)
            p.drawRoundedRect(rect, 3.0, 3.0)      # 一次调用同时画填充与描边
            if n_sel and n in sel:
                p.setPen(sel_pen)
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(rect.adjusted(-2, -2, 2, 2), 4.0, 4.0)
            elif n is hover:
                p.setPen(hov_pen)
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(rect.adjusted(-2, -2, 2, 2), 4.0, 4.0)
                # 悬停时右侧显示「拉长条」把手
                hx = x + NH + 4.0
                p.setPen(self._handle_pen)
                p.drawLine(QPointF(hx, y - 5), QPointF(hx, y + 5))
                tri = QPainterPath()
                tri.moveTo(hx + 1, y - 4)
                tri.lineTo(hx + 5, y)
                tri.lineTo(hx + 1, y + 4)
                tri.closeSubpath()
                p.setPen(Qt.NoPen)
                p.setBrush(self._handle_brush)
                p.drawPath(tri)
        p.setRenderHint(QPainter.Antialiasing, False)

    # -- 框选
    def _draw_rubber(self, p: QPainter) -> None:
        if self._rubber is None:
            return
        p.setPen(QPen(QColor("#7ec8ff"), 1, Qt.DashLine))
        c = QColor("#7ec8ff")
        c.setAlpha(38)
        p.setBrush(QBrush(c))
        p.drawRect(self._rubber)

    # -- 区间选择（在标尺/波形处拖出来，用来填充/循环）
    def _draw_range(self, p: QPainter, w: int, h: int) -> None:
        st = self.doc.state
        if not st.has_range():
            return
        xa, xb = self.ms_to_x(st.sel_t0), self.ms_to_x(st.sel_t1)
        if xb < GUTTER or xa > w:
            return
        c = QColor(RANGE_C)
        c.setAlpha(26)
        p.fillRect(QRectF(max(xa, GUTTER), BPM_H, min(xb, w) - max(xa, GUTTER), h - BPM_H), c)
        p.setPen(QPen(RANGE_C, 1.4))
        for x in (xa, xb):
            if GUTTER - 4 <= x <= w + 4:
                p.drawLine(QPointF(x, BPM_H), QPointF(x, h))
                p.setBrush(QBrush(RANGE_C))
                p.setPen(Qt.NoPen)
                p.drawRect(QRectF(x - 2.5, BPM_H + 1, 5.0, 9.0))
                p.setPen(QPen(RANGE_C, 1.4))
        dur = (st.sel_t1 - st.sel_t0) / 1000.0
        txt = f"{dur:.3f}s"
        xm = (max(xa, GUTTER) + min(xb, w)) / 2.0
        if min(xb, w) - max(xa, GUTTER) > 54:
            p.setFont(self._small)
            tw = 56.0
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor(20, 30, 40, 210)))
            p.drawRoundedRect(QRectF(xm - tw / 2, BPM_H + RULER_H - 15, tw, 14), 3, 3)
            p.setPen(QColor("#bfe2ff"))
            p.drawText(QRectF(xm - tw / 2, BPM_H + RULER_H - 15, tw, 14),
                       Qt.AlignCenter, txt)

    # -- 循环区间
    def _draw_loop(self, p: QPainter, w: int, h: int) -> None:
        st = self.doc.state
        if not st.loop_on or st.loop_b <= st.loop_a:
            return
        xa, xb = self.ms_to_x(st.loop_a), self.ms_to_x(st.loop_b)
        if xb < GUTTER or xa > w:
            return
        xa, xb = max(xa, GUTTER), min(xb, w)
        c = QColor(LOOP)
        c.setAlpha(24)
        p.fillRect(QRectF(xa, BPM_H, xb - xa, h - BPM_H), c)
        p.setPen(QPen(LOOP, 1, Qt.DashLine))
        p.drawLine(QPointF(xa, BPM_H), QPointF(xa, h))
        p.drawLine(QPointF(xb, BPM_H), QPointF(xb, h))
        # 左上角标一下，避免和「区间选择」混淆
        p.setFont(self._small)
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(QColor(16, 40, 48, 220)))
        p.drawRoundedRect(QRectF(xa + 3, BPM_H + RULER_H + 2, 62, 14), 3, 3)
        p.setPen(QColor("#8fe6f5"))
        p.drawText(QRectF(xa + 3, BPM_H + RULER_H + 2, 62, 14), Qt.AlignCenter,
                   trf("循环 {dur:.2f}s", dur=(st.loop_b - st.loop_a) / 1000.0))

    # -- 当前时间
    def _draw_playhead(self, p: QPainter, h: int) -> None:
        x = self.ms_to_x(self._pos_ms)
        if x < GUTTER - 6 or x > self.width() + 6:
            return
        p.setPen(QPen(PLAYHEAD, 1.6))
        p.drawLine(QPointF(x, BPM_H), QPointF(x, h))
        path = QPainterPath()
        path.moveTo(x - 6, BPM_H)
        path.lineTo(x + 6, BPM_H)
        path.lineTo(x, BPM_H + 8)
        path.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(PLAYHEAD))
        p.drawPath(path)

    def _draw_clip_snap_guide(self, p: QPainter, h: int) -> None:
        if self._snap_guide is None:
            return
        x = self.ms_to_x(self._snap_guide)
        if x < GUTTER or x > self.width():
            return
        p.setPen(QPen(QColor("#ffd166"), 1, Qt.DashLine))
        p.drawLine(QPointF(x, BPM_H + RULER_H), QPointF(x, self._media_bottom()))
