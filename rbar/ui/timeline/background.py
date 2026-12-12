"""静态层缓存指纹、双缓冲与平移补画。"""

from __future__ import annotations

from PySide6.QtCore import QRectF
from PySide6.QtGui import QPainter, QPixmap
from .constants import GUTTER, BG


class BackgroundCache:
    # ------------------------------------------------------------ 缓存控制
    def invalidate(self) -> None:
        """谱面/外观/音频变了以后调用，让背景缓存重画。"""
        self._rev += 1
        self._bg = None
        self.update()

    def _bg_sig(self) -> tuple:
        """背景内容指纹：只有它变了才需要重画缓存（比手动标记更省心）。"""
        st = self.doc.state
        th = self.doc.project.theme
        rows = th.active_rows()
        clip_sig = tuple(
            (c.id, c.kind, round(c.offset_ms, 4), round(c.duration_ms, 4),
             round(c.src_start_ms, 4), c.link_id,
             tuple((round(s.time_ms, 4), round(s.bpm, 6)) for s in c.timemap.segments),
             round(c.timemap.offset_ms, 4))
            for c, _x in self._clips)
        spec_sig = tuple(sorted((cid, getattr(sp, "frames", 0))
                                for cid, sp in self._specs.items()))
        fx_sig = tuple((round(float(c.t), 3), round(float(c.dur_ms), 1), c.label())
                       for c in getattr(self.doc.project, "effects", None) or [])
        return (
            round(st.px_per_ms, 9), self.width(), self.height(), st.show_waveform,
            st.snap_divisor, st.current_lane, tuple(rows),
            tuple((th.style(k).name, th.style(k).color) for k in rows),
            clip_sig, st.selected_clip_id, st.show_video, st.show_spectrum,
            round(self._dur_ms, 2), spec_sig, fx_sig,
            int(getattr(st, "selected_effect", -1)),
        )

    def _bg_buffer(self, pw: int, h: int) -> QPixmap:
        """双缓冲：重画时复用旧的那块，避免每 1.4 秒新分配 5MB 位图（那本身就要 5~20ms）。"""
        for attr in ("_bg_alt", "_bg"):
            pm = getattr(self, attr, None)
            if pm is not None and pm.width() == pw and pm.height() == h:
                return pm
        return QPixmap(pw, h)

    def _ensure_bg(self, w: int, h: int) -> None:
        """背景缓存：比控件宽 BG_MARGIN，滚动时平移复用。

        滚过 BG_MARGIN 之后**不再整块重画**（放大编辑时那是每 1.6 秒一次的
        15~33ms 卡顿，正是「隔几秒一小卡」），改成：
        把旧图左移，只重画右侧新露出来的那一条。
        """
        st = self.doc.state
        sig = self._bg_sig()
        pw = w + self.BG_MARGIN
        if self._bg is not None and self._bg_meta == sig:
            dx = (self._bg_t0 - st.view_t0) * st.px_per_ms
            if -self.BG_MARGIN + 1 <= dx <= 0.5:
                return                                  # 直接复用
            if dx < -self.BG_MARGIN + 1:
                # 平移复用：只补画右侧露出的一条
                shift = int(min(self.BG_MARGIN, -dx))
                if 0 < shift < pw - GUTTER:
                    pm = self._bg_buffer(pw, h)
                    p = QPainter(pm)
                    p.setRenderHint(QPainter.Antialiasing, False)
                    p.drawPixmap(0, 0, self._bg, shift, 0, pw - shift, h)
                    self._bg_t0 = st.view_t0             # 平移后 dx = 0
                    self._bg_alt = self._bg              # 旧的留作下次缓冲
                    self._bg = pm
                    self._xr = (float(pw - shift), float(pw))
                    p.setClipRect(QRectF(pw - shift, 0, shift, h))
                    self._render_bg_layers(p, pw, h)
                    self._xr = None
                    p.end()
                    self._bg_meta = sig
                    return
        # 全量重画
        pm = self._bg_buffer(pw, h)
        pm.fill(BG)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, False)
        self._bg_t0 = st.view_t0
        self._bg_meta = sig
        self._xr = None
        self._render_bg_layers(p, pw, h)
        p.end()
        if self._bg is not pm:
            self._bg_alt = self._bg
        self._bg = pm

    def _render_bg_layers(self, p: QPainter, pw: int, h: int) -> None:
        """画静态层；_xr 非空时表示只画那一段像素（增量补画）。"""
        st = self.doc.state
        x0, x1 = self._xrange(pw)
        self._draw_rows(p, pw, h)
        self._draw_fx(p, pw)
        if self._spec_on():
            self._draw_spectrum(p, pw)
        if st.show_waveform:
            self._draw_wave(p, pw)
        if self._clips:
            self._draw_media(p, pw)
        self._draw_grid(p, pw, h)
        self._draw_bpm_lane(p, pw)
        self._draw_ruler(p, pw)
        if x0 <= GUTTER:                    # 左侧标题栏只在全量重画时更新
            self._draw_gutter(p, h)
        if self._spec_on():
            self._draw_spec_labels(p, pw)

    def _xrange(self, w: float) -> tuple[float, float]:
        """当前要画的像素范围（增量补画时只有一条，其余是全宽）。"""
        if self._xr is None:
            return (0.0, float(w))
        return self._xr
