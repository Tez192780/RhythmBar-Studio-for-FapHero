"""可见音符、长条、皮肤与残影绘制。"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPen
from ..model import Note
from ..theme import GhostStyle, JudgeStyle, NoteStyle
from .colors import paint_brush
from .primitives import WHITE, shape_path


class NoteLayer:
    # ----------------------------------------------------------------- 音符
    def _visible(self, t_ms: float, w: float) -> list[Note]:
        speed = self.speed(w)
        traverse = (w / speed) * 1000.0
        lo = t_ms - traverse - float(self.p.chart.max_dur) - 200.0
        hi = t_ms + traverse + 200.0
        return self.p.chart.in_range(lo, hi)

    def _draw_notes(self, p: QPainter, w: float, h: float, t_ms: float) -> None:
        rs = self.rs
        th = self.th
        js: JudgeStyle = th.judge
        gs: GhostStyle = th.ghost
        jx = self.judge_x(w)
        win = max(1.0, float(js.window_ms))
        visible = self._visible(t_ms, w)
        if not visible:
            return
        pad = h * 0.8
        x_lo, x_hi = -pad, w + pad
        speed = self.speed(w)
        ghost_r = self.ghost_radius(h, gs)
        # 每种类型只解析一次颜色 / 只建一次画笔
        sig = tuple((k, s.color, s.outline, round(float(s.size), 4), round(float(s.glow), 4),
                     round(float(s.outline_w), 4))
                    for k, s in th.styles.items()) + (
            gs.mode, gs.shape, gs.color, gs.outline, float(gs.size), round(float(gs.alpha), 4),
            round(float(getattr(gs, "outline_w", 1.0)), 4),
        )
        if sig != self._style_sig:
            self._style_cache.clear()
            self._style_sig = sig

        # 长条单独处理：命中后音符头钉在判定点，长条身体随着尾巴接近不断缩短，
        # 尾巴到判定点时长度归零，整个长条才消失。
        for n in visible:
            if n.dur > 0:
                st = th.styles.get(n.type) or th.style(n.type)
                self._draw_hold_note(p, w, h, t_ms, n, st, jx, speed)

        # 先画“已越过判定点”的残影，再画正常音符，保证当前音符在最上层
        for phase in (0, 1):
            for n in visible:
                if n.dur > 0:
                    continue
                side = self.side_of(n)
                x = self.note_x(n.t, t_ms, w, side)
                y = self.lane_y(n.lane, h)
                st = th.styles.get(n.type) or th.style(n.type)
                r = self.note_radius(h, st)
                dt = t_ms - n.t
                passed = dt >= 0.0
                ghosted = passed and dt >= float(gs.delay_ms)
                if phase == 0 and not ghosted:
                    continue
                if phase == 1 and ghosted:
                    continue
                if ghosted:
                    if gs.mode == "off":
                        continue
                    if x < x_lo or x > x_hi:          # 屏幕外直接跳过（省掉 AA 光栅化）
                        continue
                    if gs.fade_s > 0:
                        alpha = max(0.0, 1.0 - max(0.0, dt - float(gs.delay_ms)) / 1000.0 / float(gs.fade_s))
                        if alpha <= 0.01:
                            continue
                    else:
                        alpha = 1.0
                    if gs.mode == "fade":
                        self._draw_note(p, st, x, y, r, alpha * 0.85, 1.0, 0.25)
                        continue
                    gst = self._ghost_style(gs, st)
                    morph_s = max(0.0, float(getattr(gs, "morph_ms", 0.0))) / 1000.0
                    elapsed = max(0.0, dt - float(gs.delay_ms)) / 1000.0
                    if morph_s > 0 and elapsed < morph_s:
                        u = max(0.0, min(1.0, elapsed / morph_s))
                        u = u * u * (3.0 - 2.0 * u)
                        angle = self._morph_angle(st, gst, u)
                        # 原音符旋转并淡出，灰块淡入。
                        # 灰块自己不旋转：否则 morph 结束时会从 90° 跳回 0°。
                        self._draw_note(p, st, x, y, r, alpha * (1.0 - u),
                                        1.0 + 0.06 * u, 0.18 * (1.0 - u), angle=angle)
                        # 采用上游的 ghost_r（残影大小只看残影设置），
                        # 但灰块本身不跟随旋转，避免 morph 结束时的角度跳变。
                        self._draw_note(p, gst, x, y, ghost_r,
                                        alpha * u * float(gs.alpha), 1.0, 0.0)
                    else:
                        self._draw_note(p, gst, x, y, ghost_r,
                                        alpha * float(gs.alpha), 1.0, 0.0)
                    continue

                # 尚未命中：正常音符
                if x < x_lo or x > x_hi:
                    continue
                k = 0.0
                if abs(dt) <= win:
                    k = 1.0 - abs(dt) / win
                self._draw_note(p, st, x, y, r, 1.0, 1.0 + 0.14 * k, 0.22 * k)

    def _draw_hold_note(
        self,
        p: QPainter,
        w: float,
        h: float,
        t_ms: float,
        n: Note,
        st: NoteStyle,
        jx: float,
        speed: float,
    ) -> None:
        """长条专用：头部命中后钉在判定点，身体缩短到 0 才消失。"""
        if t_ms >= n.end:
            return
        side = self.side_of(n)
        y = self.lane_y(n.lane, h)
        r = self.note_radius(h, st)
        pad = h * 0.8
        x_lo, x_hi = -pad, w + pad
        if t_ms >= n.t:
            # 活动中的长条：头固定在判定点保持原样，尾巴继续向判定点移动。
            xt = jx + side * (n.end - t_ms) / 1000.0 * speed
            if not (max(jx, xt) < x_lo or min(jx, xt) > x_hi):
                self._draw_hold(p, st, jx, y, r, n, t_ms, w, side, jx, h)
            self._draw_note(p, st, jx, y, r, 1.0)
            return
        # 还没命中：正常滚动，头在判定点右侧。
        x = jx + side * (n.t - t_ms) / 1000.0 * speed
        xt = jx + side * (n.end - t_ms) / 1000.0 * speed
        if max(x, xt) < x_lo or min(x, xt) > x_hi:
            return
        self._draw_hold(p, st, x, y, r, n, t_ms, w, side, jx, h)
        js = self.th.judge
        win = max(1.0, float(js.window_ms))
        k = max(0.0, 1.0 - abs(t_ms - n.t) / win)
        self._draw_note(p, st, x, y, r, 1.0, 1.0 + 0.14 * k, 0.22 * k)

    def _morph_angle(self, st: NoteStyle, gst: NoteStyle, u: float) -> float:
        """命中→残影的过渡旋转角度。

        只有「音符」和「残影」形状不同的时候才转（原设计是用 90° 旋转做形变）。
        形状相同时（例如菱形 → 菱形）绝对不能再转：菱形虽然 90° 对称看不出来，
        但六边形 / 星形 / 三角形这类不对称形状会被转歪，而且用户会看到多余的动作。
        用图片皮肤时同样不转。
        """
        if getattr(st, "image", "") or getattr(gst, "image", ""):
            return 0.0
        if str(getattr(st, "shape", "")) == str(getattr(gst, "shape", "")):
            return 0.0
        return 90.0 * max(0.0, min(1.0, float(u)))

    def _ghost_style(self, gs: GhostStyle, st: NoteStyle) -> NoteStyle:
        # 缓存键要带上音符类型和描边宽度：不同类型可以有不同的 outline_w，
        # 共用一个键会让所有残影都按第一种类型的描边宽度绘制。
        ck = ("__ghost__", str(getattr(st, "key", "")),
              round(float(getattr(st, "outline_w", 1.0)), 4))
        c = self._style_cache.get(ck)
        if c is None:
            c = NoteStyle(
                key="__ghost__",
                shape=gs.shape,
                color=gs.color,
                outline=gs.outline,
                # 灰块的描边宽度 = 音符描边宽度 × 残影自己的倍率（0 = 无描边）
                outline_w=max(0.0, float(getattr(gs, "outline_w", 1.0))) * float(st.outline_w),
                size=1.0,
                glow=0.0,
            )
            self._style_cache[ck] = c
        return c

    def _draw_hold(
        self,
        p: QPainter,
        st: NoteStyle,
        x: float,
        y: float,
        r: float,
        n: Note,
        t_ms: float,
        w: float,
        side: int,
        jx: float,
        h: float,
    ) -> None:
        """长条：从音符头一直延伸到尾巴（未来方向）。"""
        xt = self.note_x(n.end, t_ms, w, side)
        lo, hi = (x, xt) if xt >= x else (xt, x)
        thick = max(2.0, r * 0.9)
        rect = QRectF(lo, y - thick * 0.5, max(thick, hi - lo), thick)
        path = QPainterPath()
        path.addRoundedRect(rect, thick * 0.5, thick * 0.5)
        p.setPen(Qt.NoPen)
        p.setBrush(paint_brush(st.color, rect, t_ms, 0.55))
        p.drawPath(path)
        pen = QPen(paint_brush(st.outline, rect, t_ms, 0.75), 1.0)
        pen.setWidthF(max(1.0, st.outline_w * r * 1.6))
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)

    def _draw_note(
        self,
        p: QPainter,
        st: NoteStyle,
        x: float,
        y: float,
        r: float,
        alpha: float = 1.0,
        scale: float = 1.0,
        brighten: float = 0.0,
        angle: float = 0.0,
    ) -> None:
        if r <= 0.4 or alpha <= 0.01:
            return
        rr = r * scale
        if abs(angle) > 0.01:
            p.save()
            p.translate(x, y)
            p.rotate(angle)
            x = y = 0.0
        pm = self._pixmap(getattr(st, "image", ""))
        if pm is not None:
            p.save()
            p.setOpacity(max(0.0, min(1.0, alpha)))
            p.drawImage(self._image_rect(x, y, rr * 2.0, pm),
                         pm, QRectF(pm.rect()))
            p.restore()
            if abs(angle) > 0.01:
                p.restore()
            return
        path = shape_path(x, y, rr, st.shape)
        bounds = path.boundingRect()
        fill = paint_brush(st.color, bounds, self.frame_ms, alpha, WHITE, brighten)
        if st.glow > 0:
            for i in range(3, 0, -1):
                gw = st.outline_w * rr * 2.0 + i * rr * 0.45 * float(st.glow)
                pen = QPen(paint_brush(st.color, bounds, self.frame_ms, alpha * 0.20 * float(st.glow) / i), gw)
                pen.setJoinStyle(Qt.RoundJoin)
                p.setPen(pen)
                p.setBrush(Qt.NoBrush)
                p.drawPath(path)
        p.setPen(Qt.NoPen)
        p.setBrush(fill)
        p.drawPath(path)
        ow = float(st.outline_w) * rr * 2.0
        if ow > 0.05:
            pen = QPen(paint_brush(st.outline, bounds, self.frame_ms, alpha), ow)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
        if abs(angle) > 0.01:
            p.restore()
