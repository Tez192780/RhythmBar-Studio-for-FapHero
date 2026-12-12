"""媒体、波形、频谱、节拍网格与标尺的静态绘制。"""

from __future__ import annotations

import math
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPolygonF
from ...i18n import tr
from .constants import (
    GUTTER, BPM_H, RULER_H, BG_ROW, BG_ROW_ALT, BG_ROW_ACTIVE, GRID, GRID_BAR, GRID_SUB, WAVE,
    WAVE_EDGE, RULER_BG, RULER_FG, BPM_BG, fmt_time,
)


class TrackPainting:
    # -- 每个音频片段自己的频谱图
    def _draw_spectrum(self, p: QPainter, w: int) -> None:
        if not self._specs:
            return
        y0 = self._spec_top()
        hh = self._spec_h()
        if hh <= 2:
            return
        p.fillRect(QRectF(0, y0, w, hh), QColor("#070910"))
        sx0, sx1 = self._xrange(w)
        sx0 = max(GUTTER, sx0)
        if sx1 - sx0 < 1:
            return
        p.setRenderHint(QPainter.SmoothPixmapTransform, False)
        for clip in self.doc.project.audio_clips:
            sp = self._specs.get(clip.id)
            if sp is None:
                continue
            left = max(sx0, self.ms_to_x(clip.offset_ms))
            right = min(sx1, self.ms_to_x(clip.end_ms()))
            if right - left < 1:
                continue
            src0 = clip.timeline_to_source(self.x_to_ms(left))
            src1 = clip.timeline_to_source(self.x_to_ms(right))
            c0 = max(0.0, (src0 - clip.src_start_ms) / max(1e-6, sp.frame_ms))
            c1 = min(float(sp.frames),
                     (src1 - clip.src_start_ms) / max(1e-6, sp.frame_ms))
            if c1 - c0 < 0.5:
                continue
            p.drawImage(QRectF(left, y0, right - left, hh), sp.image(),
                        QRectF(c0, 0.0, c1 - c0, float(sp.bins)))
        p.setRenderHint(QPainter.SmoothPixmapTransform, False)

    def _draw_spec_labels(self, p: QPainter, w: int) -> None:
        """频率刻度画在左侧标题栏里（要在 _draw_gutter 之后画）。"""
        sp = self._spec
        if sp is None:
            return
        y0 = self._spec_top()
        hh = self._spec_h()
        if hh <= 8:
            return
        p.setFont(self._ruler_font)
        for f, row in sp.freq_labels():
            yy = y0 + (row + 0.5) / sp.bins * hh
            p.setPen(QPen(QColor(255, 255, 255, 26)))
            p.drawLine(QPointF(GUTTER, yy), QPointF(w, yy))
            p.setPen(QColor("#93a1b0"))
            txt = f"{int(f)}" if f < 1000 else f"{f / 1000:g}k"
            p.drawText(QRectF(6, yy - 7, GUTTER - 12, 14), Qt.AlignRight | Qt.AlignVCenter, txt)
        p.setPen(QColor("#5c6672"))
        p.drawText(QRectF(6, y0 - 13, GUTTER - 12, 12), Qt.AlignRight | Qt.AlignTop, tr("Hz"))

    def _draw_media(self, p: QPainter, w: int) -> None:
        if not self._clips:
            return
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        # 视频轨
        vh = self._video_h()
        if vh > 0:
            y0 = self._video_top()
            p.fillRect(QRectF(0, y0, w, vh), QColor("#0d1013"))
            for clip, fs in self._video_items:
                rect = self._clip_rect(clip)
                if rect.right() < GUTTER or rect.left() > w + 30:
                    continue
                if fs is not None and getattr(fs, "count", 0):
                    sw, sh = fs.thumb_w, fs.thumb_h
                    scale = (vh - 2.0) / max(1, sh)
                    a = max(0, int((self.x_to_ms(max(GUTTER, rect.left()))
                                    - clip.offset_ms + clip.src_start_ms)
                                   / max(1.0, fs.step_ms)) - 1)
                    b = min(fs.count - 1, int((self.x_to_ms(min(w, rect.right()))
                                               - clip.offset_ms + clip.src_start_ms)
                                              / max(1.0, fs.step_ms)) + 1)
                    for i in range(a, b + 1):
                        img = fs.image(i)
                        if img is None:
                            continue
                        x = self.ms_to_x(clip.offset_ms + fs.time_of(i) - clip.src_start_ms)
                        xn = (self.ms_to_x(clip.offset_ms + fs.time_of(i + 1) - clip.src_start_ms)
                              if i + 1 < fs.count else x + fs.step_ms * self.doc.state.px_per_ms)
                        cell = max(1.0, min(xn, rect.right()) - max(x, rect.left()))
                        if cell <= 0.5:
                            continue
                        img_w = sw * scale
                        src_x, src_w = 0.0, float(sw)
                        if img_w > cell:
                            src_w = sw * (cell / img_w)
                            src_x = (sw - src_w) * 0.5
                            img_w = cell
                        p.drawImage(QRectF(max(x, rect.left()), rect.top(), img_w, rect.height()),
                                    img, QRectF(src_x, 0.0, src_w, float(sh)))
                self._draw_clip_frame(p, clip, rect, QColor("#1e5a8c"), QColor("#7ec8ff"))
        # 音频轨
        ah = self._audio_h()
        if ah > 0:
            y0 = self._audio_top()
            if not self.doc.state.show_waveform:
                p.fillRect(QRectF(0, y0, w, ah), QColor("#101619"))
            for clip, _pk in self._audio_items:
                rect = self._clip_rect(clip)
                if rect.right() < GUTTER or rect.left() > w + 30:
                    continue
                self._draw_clip_frame(p, clip, rect, QColor("#1e6b52"), QColor("#5fe0a0"))
        p.setRenderHint(QPainter.SmoothPixmapTransform, False)
        if vh > 0:
            p.setPen(QPen(QColor("#39414b")))
            p.drawLine(QPointF(0, self._video_top()), QPointF(w, self._video_top()))
            p.drawLine(QPointF(0, self._video_top() + vh), QPointF(w, self._video_top() + vh))
        if ah > 0:
            p.setPen(QPen(QColor("#39414b")))
            p.drawLine(QPointF(0, self._audio_top()), QPointF(w, self._audio_top()))
            p.drawLine(QPointF(0, self._audio_top() + ah), QPointF(w, self._audio_top() + ah))

    def _draw_clip_frame(self, p: QPainter, clip, rect: QRectF, tint: QColor, edge: QColor) -> None:
        selected = clip.id == self.doc.state.selected_clip_id
        fill = QColor(tint)
        fill.setAlpha(55)
        p.setBrush(QBrush(fill))
        p.setPen(QPen(QColor("#ffffff") if selected else edge, 2.0 if selected else 1.2))
        p.drawRoundedRect(rect, 3, 3)
        if rect.width() > 46:
            self._small.setBold(selected)
            p.setFont(self._small)
            label_rect = QRectF(rect.left() + 4, rect.top() + 2,
                                min(rect.width() - 8, 280), 14)
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor(235, 244, 252, 215)))
            p.drawRoundedRect(label_rect, 2, 2)
            p.setPen(QColor("#16202a"))
            icon = "🎬" if clip.kind == "video" else "♪"
            link = " 🔗" if clip.link_id else ""
            p.drawText(label_rect.adjusted(4, 0, -3, 0), Qt.AlignVCenter | Qt.AlignLeft,
                       f"{icon} {clip.label}{link}")
            self._small.setBold(False)

    # -- 各行底
    def _draw_rows(self, p: QPainter, w: int, h: int) -> None:
        rows = self.rows()
        top = self._rows_top()
        rh = self._row_h()
        rx0, rx1 = self._xrange(w)
        rw = max(1.0, rx1 - rx0)
        for i, key in enumerate(rows):
            y = self.row_y(i)
            active = i == self.doc.state.current_lane
            p.fillRect(QRectF(rx0, y, rw, rh),
                       BG_ROW_ACTIVE if active else (BG_ROW if i % 2 == 0 else BG_ROW_ALT))
            st = self.doc.project.theme.style(key)
            if rx0 <= 3:                        # 左侧类型色条只在全量时画
                p.fillRect(QRectF(0, y, 3, rh), QColor(st.color))
            p.setPen(QPen(QColor("#2b3037")))
            p.drawLine(QPointF(rx0, y + rh), QPointF(rx1, y + rh))
        bottom = top + len(rows) * rh
        p.fillRect(QRectF(rx0, bottom, rw, max(0.0, h - bottom)), QColor("#15171b"))

    # -- 特效轨道
    def _draw_fx(self, p: QPainter, w: int) -> None:
        y0 = self._fx_top()
        hh = self._fx_h()
        rx0, rx1 = self._xrange(w)
        p.fillRect(QRectF(rx0, y0, max(1.0, rx1 - rx0), hh), QColor("#1b1622"))
        p.setPen(QPen(QColor("#33294a")))
        p.drawLine(QPointF(0, y0), QPointF(w, y0))
        p.drawLine(QPointF(0, y0 + hh), QPointF(w, y0 + hh))
        cues = list(getattr(self.doc.project, "effects", None) or [])
        sel = getattr(self.doc.state, "selected_effect", -1)
        p.setFont(self._small)
        for i, cue in enumerate(cues):
            x = self.ms_to_x(float(cue.t))
            if x < rx0 - 40 or x > rx1 + 40:
                continue
            active = i == sel
            cy = y0 + hh * 0.5
            # 持续时间条
            x2 = self.ms_to_x(float(cue.t) + float(cue.dur_ms))
            if x2 - x > 2:
                p.fillRect(QRectF(x, y0 + hh - 6, x2 - x, 3),
                           QColor("#9d6bff") if active else QColor("#6a4aa8"))
            # 标记：小菱形
            rr = 6.0 if active else 5.0
            poly = QPolygonF([
                QPointF(x, cy - rr), QPointF(x + rr, cy),
                QPointF(x, cy + rr), QPointF(x - rr, cy),
            ])
            p.setPen(QPen(QColor("#ffffff") if active else QColor("#c9b8ee"), 1.2))
            p.setBrush(QBrush(QColor("#ffd166") if active else QColor("#9d6bff")))
            p.drawPolygon(poly)
            p.setPen(QColor("#e6edf3") if active else QColor("#b8aecf"))
            p.drawText(QRectF(x + rr + 3, y0, 160, hh),
                       Qt.AlignVCenter | Qt.AlignLeft, " + ".join(tr(spec.label()) for spec in cue.specs))
        if not cues and rx0 <= GUTTER + 2:
            p.setPen(QColor("#5b5470"))
            p.drawText(QRectF(GUTTER + 12, y0, w - GUTTER - 20, hh),
                       Qt.AlignVCenter | Qt.AlignLeft,
                       tr("特效轨：双击这里添加一个特效点"))

    def _draw_fx_label(self, p: QPainter, h: int) -> None:
        y0 = self._fx_top()
        hh = self._fx_h()
        p.fillRect(QRectF(0, y0, GUTTER, hh), QColor("#191424"))
        p.setPen(QColor("#c9a8ff"))
        p.setFont(self._small)
        p.drawText(QRectF(8, y0, GUTTER - 12, hh),
                   Qt.AlignVCenter | Qt.AlignLeft, tr("特效轨"))

    # -- 每个音频片段自己的波形
    def _draw_wave(self, p: QPainter, w: int) -> None:
        y0 = self._wave_top()
        hh = self._wave_h()
        if hh <= 1:
            return
        p.fillRect(QRectF(0, y0, w, hh), QColor("#151a20"))
        p.setPen(QPen(QColor("#262c34")))
        p.drawLine(QPointF(0, y0), QPointF(w, y0))
        if not self._audio_items:
            if self._xr is None:
                p.setPen(QColor("#4a5560"))
                p.setFont(self._small)
                p.drawText(QRectF(GUTTER + 12, y0, w - GUTTER - 20, hh), Qt.AlignCenter,
                           tr("未加载音频 —— 把 mp3 / wav / flac 拖进窗口，或点工具栏「打开音频」"))
            return
        for clip, pk in self._audio_items:
            if pk is None or len(pk) == 0:
                continue
            rect = self._clip_rect(clip)
            left = max(GUTTER, rect.left())
            right = min(w, rect.right())
            if right - left < 2:
                continue
            cols = max(2, int(right - left))
            idx = np.linspace(0, len(pk) - 1, cols).astype(np.int64)
            vals = np.clip(pk[idx], 0.0, 1.0)
            mid = rect.top() + rect.height() * 0.5
            half = max(1.0, rect.height() * 0.46)
            xs = np.arange(cols, dtype=np.float32) + left
            top = [QPointF(float(xs[i]), float(mid - vals[i] * half)) for i in range(cols)]
            bottom = [QPointF(float(xs[i]), float(mid + vals[i] * half))
                      for i in range(cols - 1, -1, -1)]
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(WAVE))
            p.drawPolygon(QPolygonF(top + bottom))
            p.setPen(QPen(WAVE_EDGE, 1))
            p.drawPolyline(QPolygonF(top))
            p.drawLine(QPointF(left, mid), QPointF(right, mid))
        p.setPen(QPen(QColor("#39414b")))
        p.drawLine(QPointF(0, y0 + hh), QPointF(w, y0 + hh))

    # -- 节拍网格（每个音频片段自己的 BPM；空档不画）
    def _draw_grid(self, p: QPainter, w: int, h: int) -> None:
        st = self.doc.state
        gx0, gx1 = self._xrange(w)
        t0, t1 = self.x_to_ms(max(GUTTER, gx0)), self.x_to_ms(gx1)
        top = BPM_H + RULER_H
        div = max(1.0, st.snap_divisor or 1.0)
        if not self.doc.project.audio_clips:
            tm = self.doc.project.chart.timemap
            p.setPen(QPen(GRID_SUB, 1))
            for t in tm.grid_lines(t0, t1, div, limit=3000):
                x = self.ms_to_x(t)
                if x >= GUTTER:
                    p.drawLine(QPointF(x, top), QPointF(x, h))
            p.setFont(self._ruler_font)
            for t in tm.grid_lines(t0, t1, 1.0, limit=1200):
                x = self.ms_to_x(t)
                if x < GUTTER:
                    continue
                b = tm.beat(t)
                is_bar = abs(b - round(b / 4.0) * 4.0) < 1e-6
                p.setPen(QPen(GRID_BAR if is_bar else GRID, 1))
                p.drawLine(QPointF(x, top), QPointF(x, h))
                if is_bar:
                    p.setPen(QColor("#5c6672"))
                    p.drawText(QPointF(x + 3, top + 11),
                               str(int(round(b / 4.0)) + 1))
            return
        for clip in self.doc.project.audio_clips:
            left = max(t0, clip.offset_ms)
            right = min(t1, clip.end_ms())
            if right <= left:
                continue
            tm = clip.timemap
            s0 = clip.timeline_to_source(left)
            s1 = clip.timeline_to_source(right)
            respace = (tm.ms(tm.beat(s0) + 1.0) - tm.ms(tm.beat(s0))
                       if st.px_per_ms else 0.0)
            beat_px = max(1e-6, respace * st.px_per_ms)
            clip_l = self.ms_to_x(clip.offset_ms)
            clip_r = self.ms_to_x(clip.end_ms())
            if beat_px / div >= 7.0:
                p.setPen(QPen(GRID_SUB, 1))
                for src in tm.grid_lines(s0, s1, div, limit=3000):
                    t = clip.source_to_timeline(src)
                    x = self.ms_to_x(t)
                    if x >= max(GUTTER, clip_l) and x <= clip_r:
                        p.drawLine(QPointF(x, top), QPointF(x, h))
            p.setFont(self._ruler_font)
            for src in tm.grid_lines(s0, s1, 1.0, limit=1200):
                t = clip.source_to_timeline(src)
                x = self.ms_to_x(t)
                if x < max(GUTTER, clip_l) or x > clip_r:
                    continue
                b = tm.beat(src)
                is_bar = abs(b - round(b / 4.0) * 4.0) < 1e-6
                p.setPen(QPen(GRID_BAR if is_bar else GRID, 1))
                p.drawLine(QPointF(x, top), QPointF(x, h))
                if is_bar:
                    p.setPen(QColor("#5c6672"))
                    p.drawText(QPointF(x + 3, top + 11),
                               str(int(round(b / 4.0)) + 1))

    # -- BPM 段（按音频片段分段显示）
    def _draw_bpm_lane(self, p: QPainter, w: int) -> None:
        p.fillRect(QRectF(0, 0, w, BPM_H), BPM_BG)
        p.setFont(self._small)
        if not self.doc.project.audio_clips:
            tm = self.doc.project.chart.timemap
            segs = tm.segments
            for i, s in enumerate(segs):
                x = self.ms_to_x(s.time_ms)
                nx = (self.ms_to_x(segs[i + 1].time_ms)
                      if i + 1 < len(segs) else w)
                a, b = max(x, GUTTER), min(nx, w)
                if b <= a:
                    continue
                p.fillRect(QRectF(a, 2, b - a, BPM_H - 4),
                           QColor("#2f6f4f") if i % 2 == 0 else QColor("#2b5c74"))
                p.setPen(QColor("#dfe7ee"))
                if b - a > 46:
                    p.drawText(QRectF(a + 5, 0, b - a - 8, BPM_H),
                               Qt.AlignVCenter | Qt.AlignLeft, f"{s.bpm:g}")
            return
        for clip in self.doc.project.audio_clips:
            left = max(self.ms_to_x(clip.offset_ms), GUTTER)
            right = min(self.ms_to_x(clip.end_ms()), w)
            if right <= left:
                continue
            tm = clip.timemap
            segs = tm.segments
            for i, s in enumerate(segs):
                x = self.ms_to_x(clip.source_to_timeline(s.time_ms))
                nx_src = (segs[i + 1].time_ms if i + 1 < len(segs)
                          else clip.source_end_ms())
                nx = self.ms_to_x(clip.source_to_timeline(nx_src))
                a = max(left, x)
                b = min(right, nx)
                if b <= a:
                    continue
                col = QColor("#2f6f4f") if i % 2 == 0 else QColor("#2b5c74")
                p.fillRect(QRectF(a, 2, max(0.0, b - a), BPM_H - 4), col)
                p.setPen(QPen(QColor("#0e1114"), 1))
                p.drawLine(QPointF(a, 0), QPointF(a, BPM_H))
                p.setPen(QColor("#dfe7ee"))
                if b - a > 46:
                    p.drawText(QRectF(a + 5, 0, b - a - 8, BPM_H),
                               Qt.AlignVCenter | Qt.AlignLeft, f"{s.bpm:g}")
            # 拍 0 标记
            x0 = self.ms_to_x(clip.source_to_timeline(tm.offset_ms))
            if left <= x0 <= right:
                p.setPen(QPen(QColor("#ffd166"), 1, Qt.DashLine))
                p.drawLine(QPointF(x0, 0), QPointF(x0, BPM_H))
                p.setPen(Qt.NoPen)
                p.setBrush(QBrush(QColor("#ffd166")))
                p.drawEllipse(QPointF(x0, BPM_H - 3), 2.5, 2.5)
                p.setBrush(Qt.NoBrush)

    # -- 时间标尺
    def _draw_ruler(self, p: QPainter, w: int) -> None:
        y = BPM_H
        p.fillRect(QRectF(0, y, w, RULER_H), RULER_BG)
        st = self.doc.state
        span_ms = max(1.0, (w - GUTTER) / max(1e-6, st.px_per_ms))
        steps = [10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 15000, 30000, 60000, 120000]
        step = steps[-1]
        for s in steps:
            if s * st.px_per_ms >= 62:
                step = s
                break
        rx0, rx1 = self._xrange(w)
        t0, t1 = self.x_to_ms(max(GUTTER, rx0)), self.x_to_ms(rx1)
        p.setFont(self._ruler_font)
        start = math.floor(t0 / step) * step
        t = start
        while t <= t1:
            x = self.ms_to_x(t)
            if x >= GUTTER - 1:
                p.setPen(QColor("#3d454e"))
                p.drawLine(QPointF(x, y + RULER_H - 6), QPointF(x, y + RULER_H))
                p.setPen(RULER_FG)
                p.drawText(QPointF(x + 3, y + 13), fmt_time(max(0.0, t)))
            t += step
        p.setPen(QColor("#0c0e11"))
        p.drawLine(QPointF(0, y + RULER_H), QPointF(w, y + RULER_H))
        _ = span_ms

    # -- 左侧行标题
    def _draw_gutter(self, p: QPainter, h: int) -> None:
        p.fillRect(QRectF(0, 0, GUTTER, h), QColor("#15171b"))
        p.setPen(QPen(QColor("#2b3037")))
        p.drawLine(QPointF(GUTTER, 0), QPointF(GUTTER, h))
        p.setFont(self._small)
        rows = self.rows()
        rh = self._row_h()
        for i, key in enumerate(rows):
            y = self.row_y(i)
            st = self.doc.project.theme.style(key)
            active = i == self.doc.state.current_lane
            if active:
                p.fillRect(QRectF(0, y, GUTTER - 1, rh), QColor("#2a3038"))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor(st.color)))
            p.drawRoundedRect(QRectF(8, y + rh * 0.5 - 6, 12, 12), 2.5, 2.5)
            p.setPen(QColor("#e6edf3") if active else QColor("#9aa4af"))
            p.drawText(QRectF(26, y, GUTTER - 30, rh), Qt.AlignVCenter | Qt.AlignLeft,
                       f"{i + 1} {st.name}")
        self._draw_fx_label(p, h)
        # 轨道标签
        if self._video_h() > 0:
            p.fillRect(QRectF(0, self._video_top(), GUTTER, self._video_h()),
                       QColor("#131a21"))
            p.setPen(QColor("#7ec8ff"))
            p.drawText(QRectF(8, self._video_top(), GUTTER - 12, self._video_h()),
                       Qt.AlignVCenter | Qt.AlignLeft, tr("视频轨"))
        if self._audio_h() > 0:
            p.fillRect(QRectF(0, self._audio_top(), GUTTER, self._audio_h()),
                       QColor("#121c19"))
            p.setPen(QColor("#5fe0a0"))
            p.drawText(QRectF(8, self._audio_top(), GUTTER - 12, self._audio_h()),
                       Qt.AlignVCenter | Qt.AlignLeft, tr("音频轨"))
        # BPM 区角标（当前片段/当前时间所在音频片段）
        clip = self.doc.project.clip_by_id(self.doc.state.selected_clip_id)
        if clip is None or clip.kind != "audio":
            clip = self.doc.project.audio_clip_at(self._pos_ms)
        bpm_txt = "—"
        if clip is not None:
            src = clip.timeline_to_source(self._pos_ms)
            bpm_txt = f"{clip.timemap.bpm_at(src):g}"
        p.setPen(QColor("#8b949e"))
        p.drawText(QRectF(8, 0, GUTTER - 12, BPM_H), Qt.AlignVCenter | Qt.AlignLeft,
                   f"BPM  {bpm_txt}")
