"""判定分段、过渡和判定形状绘制。"""

from __future__ import annotations

import math
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QPainter, QPainterPath, QPen, QRadialGradient
from ..theme import JudgeStyle, NoteStyle
from .colors import paint_brush, sample_color
from .primitives import qc, WHITE, shape_path


class JudgeLayer:
    # ------------------------------------------------------------ 判定区分段
    def judge_segments(self) -> list:
        """按开始时间排好序的段落列表（元素带 .start_ms / .end_ms / .style）。"""
        segs = list(getattr(self.th, "segments", None) or [])
        return sorted(segs, key=lambda s: float(getattr(s, "start_ms", 0.0)))

    @staticmethod
    def _seg_contains(seg, t: float) -> bool:
        st = float(getattr(seg, "start_ms", 0.0))
        en = float(getattr(seg, "end_ms", 0.0))
        return t >= st and (en <= st or t < en)

    def _style_at(self, t: float):
        for seg in self.judge_segments():
            if self._seg_contains(seg, t):
                st = getattr(seg, "style", None)
                if st is not None:
                    return st
        return None

    def _fade_half(self) -> float:
        fd = getattr(self.th, "fade", None)
        if fd is None or not getattr(fd, "enabled", False):
            return 0.0
        return max(0.0, float(getattr(fd, "ms", 0.0))) * 0.5

    def _boundaries(self) -> list[float]:
        segs = self.judge_segments()
        return [float(getattr(s, "start_ms", 0.0)) for s in segs[1:]]

    def judge_layers(self, t_ms: float) -> list[tuple[object, float]]:
        """当前时刻要画的判定区：[(样式, 不透明度)]，过渡中会有两层交叉淡化。"""
        segs = self.judge_segments()
        base = self.th.judge
        if not segs:
            return [(base, 1.0)]
        cur = self._style_at(t_ms) or base
        half = self._fade_half()
        if half <= 0.0:
            return [(cur, 1.0)]
        for b in self._boundaries():
            if abs(t_ms - b) < half:
                u = (t_ms - (b - half)) / (2.0 * half)
                u = max(0.0, min(1.0, u))
                u = u * u * (3.0 - 2.0 * u)
                left = self._style_at(b - 0.5) or base
                right = self._style_at(b + 0.5) or base
                return [(left, 1.0 - u), (right, u)]
        return [(cur, 1.0)]

    def fade_dip(self, t_ms: float) -> float:
        """过渡期的"淡出再淡入"程度：1 = 正常，0 = 完全淡出（用于轴线/音符）。"""
        half = self._fade_half()
        if half <= 0.0:
            return 1.0
        for b in self._boundaries():
            if abs(t_ms - b) < half:
                u = (t_ms - (b - half)) / (2.0 * half)
                return abs(2.0 * max(0.0, min(1.0, u)) - 1.0)
        return 1.0

    def _draw_judge_layers(self, p: QPainter, w: float, h: float, t_ms: float,
                           layers: list[tuple[object, float]], draw_mini: bool = True) -> None:
        """按层画判定区；每层临时把 theme.judge 指向该段样式（绘制代码都读这个字段）。"""
        if not layers:
            return
        orig = self.th.judge
        try:
            for style, op in layers:
                if op <= 0.002:
                    continue
                self.th.judge = style
                p.setOpacity(max(0.0, min(1.0, op)))
                self._draw_judge(p, w, h, t_ms, draw_mini=draw_mini)
        finally:
            self.th.judge = orig
            p.setOpacity(1.0)

    # --------------------------------------------------------------- 判定点
    def _judge_pulse(self, t_ms: float) -> float:
        js: JudgeStyle = self.th.judge
        if not js.pulse:
            return 0.0
        clip = self.p.audio_clip_at(t_ms)
        if clip is None:
            if self.p.audio_clips:
                return 0.0
            tm = self.p.chart.timemap
            b = tm.beat(t_ms)
        else:
            tm = clip.timemap
            b = tm.beat(clip.timeline_to_source(t_ms))
        frac = b - math.floor(b)
        decay = math.exp(-frac * 5.0)
        accent = 1.0 if abs((math.floor(b) % 4)) < 1e-6 else 0.55
        return decay * accent * max(0.0, min(1.0, float(js.pulse_strength)))

    def _draw_judge(self, p: QPainter, w: float, h: float, t_ms: float,
                    draw_mini: bool = True) -> None:
        js: JudgeStyle = self.th.judge
        if str(getattr(js, "mode", "diamond")) == "dumbbell":
            self._draw_judge_dumbbell(p, w, h, t_ms)
            return
        jx = self.judge_x(w)
        pulse = self._judge_pulse(t_ms)
        if js.line_alpha > 0 or pulse > 0:
            a = max(0.0, js.line_alpha) + 0.5 * pulse * max(0.0, js.line_alpha + 0.10)
            pen = QPen(qc(WHITE, min(0.9, a)))
            pen.setWidthF(max(1.0, js.line_w * h * (1.0 + 0.6 * pulse)))
            p.setPen(pen)
            p.drawLine(QPointF(jx, h * 0.04), QPointF(jx, h * 0.96))
        if pulse > 0.02:
            r = h * (0.55 + 0.35 * pulse)
            g = QRadialGradient(QPointF(jx, h * 0.5), r)
            g.setColorAt(0.0, qc(WHITE, 0.22 * pulse))
            g.setColorAt(1.0, qc(WHITE, 0.0))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(g))
            p.drawEllipse(QPointF(jx, h * 0.5), r, r)
        self._draw_judge_diamond(p, w, h, t_ms)

    def _draw_judge_dumbbell(self, p: QPainter, w: float, h: float, t_ms: float) -> None:
        """哑铃判定点：上下圆点 + 细竖杆 + 沿杆滑动的横胶囊。

        几何以 Beat 中轴为中心上下对称；绘制顺序为 杆 → 圆点 → 胶囊，
        胶囊永远在最上层，不会被杆、圆点或音符遮住。
        """
        js: JudgeStyle = self.th.judge
        jx = self.judge_x(w)
        # 命中前后都要参与：渐大发生在命中之前，所以回看得比判定窗口更远
        span = max(float(js.window_ms),
                   float(getattr(js, "db_tint_ramp_ms", 140.0)),
                   float(getattr(js, "db_pop_ms", 320.0)) / 2.0,
                   float(getattr(js, "db_shake_ms", 320.0)) / 2.0,
                   float(getattr(js, "db_cap_pop_ms", 280.0)) / 2.0)
        n, dt = self._judge_target(t_ms, span)
        st = self.th.styles.get(n.type) if n is not None else None
        if n is not None and st is None:
            st = NoteStyle(key=n.type, name=n.type)

        # 命中染色：命中前就开始向该 Beat 的颜色渐变，命中那一帧达到最浓，然后慢慢退回
        k = 0.0
        hit = n is not None and abs(dt) <= span
        if hit and js.flash:
            k = self._tint_k(dt) * max(0.0, min(1.0, float(js.tint)))
        db_color = js.db_color or js.idle_color
        tint = sample_color(st.color, t_ms) if st is not None and k > 0.001 else None
        outline_w_scale = max(0.0, float(getattr(js, "db_outline_w", 1.0)))
        outline_alpha = max(0.0, min(1.0, float(getattr(js, "db_outline_alpha", 1.0))))
        outline_src = (str(getattr(js, "db_outline_color", "") or "")
                       or (st.outline if st is not None else "#141a20"))
        outline_on = outline_w_scale > 0.001 and outline_alpha > 0.001

        # 胶囊下落进程：最高点 0 → 最低点 1；用来把"渐大"夹到不超过下落时长
        half_n = max(0.01, float(getattr(js, "db_half_len", 0.31))
                     * max(0.2, float(getattr(js, "db_scale", 1.0))))
        top_n = 0.5 - self._top_mult(n) * half_n
        dip_n = 0.5 + self._dip_mult(n) * half_n
        yn = self._capsule_ynorm(t_ms)

        # 渐大段长度：由膨胀时长决定，但不超过这一拍的下落时长（不会从上升段就开始胀）
        frac_n, prev_n, next_n, idle_n = self._judge_phase(t_ms)
        period = (float(next_n.t) - float(prev_n.t)) if (prev_n and next_n) else 0.0
        rise = max(0.05, min(0.95, float(getattr(js, "db_rise_frac", 0.71))))
        fall_ms = (1.0 - rise) * period if period > 0 else 0.0
        cap_total = float(getattr(js, "db_cap_pop_ms", 280.0))
        ramp = cap_total * 0.5
        if fall_ms > 0.0:
            ramp = min(ramp, max(1.0, fall_ms))
        # 密集节拍下抑制抖动叠加：一拍的时长越短，抖动越弱
        shake_dur = max(1.0, float(getattr(js, "db_shake_dur_ms", 600.0)))
        dense = max(0.15, min(1.0, period / shake_dur)) if period > 0 else 1.0

        pop_circle, scale, dx, dy, cap_pop = self._dumbbell_feedback(
            st, dt, h, hit, ramp=ramp, dense=dense)
        cy, y_top, y_bot, r_c, half_px = self._dumbbell_geometry(h)
        scale_geo = max(0.2, float(getattr(js, "db_scale", 1.0)))
        cw = max(2.0, float(getattr(js, "db_capsule_w", 0.26)) * h * scale_geo)
        ch = max(2.0, float(getattr(js, "db_capsule_h", 0.10)) * h * scale_geo)
        hw = max(1.0, float(getattr(js, "db_handle_w", 0.016)) * h * scale_geo)

        p.save()
        bounds = QRectF(jx - cw * 0.5, y_top - r_c, cw, y_bot - y_top + 2 * r_c)
        color = paint_brush(db_color, bounds, t_ms, tint=tint, amount=k)
        outline = paint_brush(outline_src, bounds, t_ms, outline_alpha)
        p.translate(jx + dx, cy + dy)
        p.scale(scale, scale)
        p.translate(-jx, -cy)

        # 1) 竖杆：实心纯色杆 + 两侧描边（中间不留空，所以不会透出背景）
        rod_w = max(2.0, hw * 2.0)
        rod = QRectF(jx - rod_w * 0.5, y_top, rod_w, max(1.0, y_bot - y_top))
        rod_path = QPainterPath()
        rod_path.addRoundedRect(rod, rod_w * 0.5, rod_w * 0.5)
        p.setPen(QPen(outline, hw * 0.7 * outline_w_scale) if outline_on else Qt.NoPen)
        p.setBrush(color)
        p.drawPath(rod_path)

        # 2) 上下圆点（A 反馈时在命中瞬间膨胀）
        rr = r_c * pop_circle
        p.setPen(QPen(outline, r_c * 0.30 * outline_w_scale) if outline_on else Qt.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(jx, y_top), rr, rr)
        p.drawEllipse(QPointF(jx, y_bot), rr, rr)

        # 3) 滑动的横胶囊：最后画，永远压在最上层
        cap_y = min(h - ch * 0.5, max(ch * 0.5, yn * h))
        cw2, ch2 = cw * cap_pop, ch * cap_pop
        rect = QRectF(jx - cw2 * 0.5, cap_y - ch2 * 0.5, cw2, ch2)
        path = QPainterPath()
        path.addRoundedRect(rect, ch2 * 0.5, ch2 * 0.5)
        p.setPen(QPen(outline, ch * 0.16 * outline_w_scale) if outline_on else Qt.NoPen)
        p.setBrush(color)
        p.drawPath(path)

        # 命中扩散圈（默认关）
        if hit and k > 0.02 and bool(getattr(js, "db_ring", False)) and st is not None:
            rad = cw * (0.55 + 0.55 * (1.0 - k))
            p.setPen(QPen(paint_brush(st.color, bounds, t_ms, 0.5 * k), max(1.0, cw * 0.03)))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(jx, cap_y), rad, rad)
        p.restore()

    def _draw_judge_diamond(self, p: QPainter, w: float, h: float, t_ms: float,
                            draw_mini: bool = True) -> None:
        """常驻的 45° 灰白菱形；音符命中后按该音符颜色闪一下。"""
        js: JudgeStyle = self.th.judge
        if not js.idle:
            return
        jx = self.judge_x(w)
        n, dt = self._judge_target(t_ms)
        st = self.th.styles.get(n.type) if n is not None else None
        if n is not None and st is None:
            # 未知类型（手改工程/旧数据）也要能画，不能 AttributeError
            st = NoteStyle(key=n.type, name=n.type)
        y = self.lane_y(n.lane, h) if n is not None else h * 0.5
        # 判定点大小只由判定点自身设置决定，不能跟着当前音符类型的 size 变。
        base_r = 0.5 * float(self.rs.note_size) * self.content_h(h)
        r = base_r * float(js.idle_scale)
        k = 0.0
        if n is not None and js.flash and 0.0 <= dt <= float(js.flash_ms):
            k = 1.0 - dt / max(1.0, float(js.flash_ms))
            k *= max(0.0, min(1.0, float(js.tint)))
        # 命中瞬间的扩散圈：只在判定点附近轻轻一圈，不要撑到 Beat 行之外
        if k > 0.02 and js.ring and st is not None:
            rr = r * (1.0 + 1.0 * (1.0 - k))
            pen = QPen(paint_brush(st.color, QRectF(jx - rr, y - rr, 2 * rr, 2 * rr), t_ms, 0.45 * k), 1.0)
            pen.setWidthF(max(1.0, r * 0.12 * k))
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(jx, y), rr, rr)
        tint = sample_color(st.color, t_ms) if st is not None and k > 0 else None
        if k > 0.02:
            # 光晕：横向略长、纵向收紧（椭圆），衰减快，外圈用同色透明。
            # 半径由「光晕半径倍率」控制，默认 1.85×判定菱形半径。
            glow_rx = max(0.5, float(getattr(js, "glow_radius", 1.85))) * r
            glow_ry = glow_rx * 0.676
            a0 = 0.46 * k * float(js.glow)
            gcol = tint or sample_color(js.idle_color, t_ms)
            g = QRadialGradient(QPointF(jx, y), glow_rx)
            g.setColorAt(0.0, qc(gcol, a0))
            g.setColorAt(0.45, qc(gcol, a0 * 0.55))
            g.setColorAt(0.78, qc(gcol, a0 * 0.18))
            g.setColorAt(1.0, qc(gcol, 0.0))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(g))
            p.drawEllipse(QPointF(jx, y), glow_rx, glow_ry)
        rr = r * (1.0 + 0.26 * k)
        pm = self._pixmap(getattr(js, "image", ""))
        idle_alpha = max(0.0, min(1.0, float(getattr(js, "idle_alpha", 1.0))))
        if pm is not None:
            p.save()
            p.setOpacity(idle_alpha)
            p.drawImage(self._image_rect(jx, y, rr * 2.0, pm),
                         pm, QRectF(pm.rect()))
            p.restore()
        else:
            path = shape_path(jx, y, rr, getattr(js, "shape", "diamond"))
            p.save()
            p.setOpacity(idle_alpha)
            p.setPen(Qt.NoPen)
            p.setBrush(paint_brush(js.idle_color, path.boundingRect(), t_ms, tint=tint, amount=k))
            p.drawPath(path)
            ow_scale = max(0.0, float(getattr(js, "dia_outline_w", 0.17)))
            ow_alpha = max(0.0, min(1.0, float(getattr(js, "dia_outline_alpha", 1.0))))
            if ow_scale > 0.001 and ow_alpha > 0.001:
                oc = str(getattr(js, "dia_outline_color", "") or "")
                if not oc:
                    oc = st.outline if st is not None else "#141a20"
                pen = QPen(paint_brush(oc, path.boundingRect(), t_ms, ow_alpha), max(0.9, rr * ow_scale))
                pen.setJoinStyle(Qt.RoundJoin)
                p.setPen(pen)
                p.setBrush(Qt.NoBrush)
                p.drawPath(path)
            p.restore()
        # 小菱形：叠在判定菱形之上、音符之下（本函数在音符之前绘制）
        # draw_mini=False 时延后到中轴线之后再画（中轴线只压大菱形）
        if draw_mini:
            self._draw_judge_mini(p, w, h, t_ms)

    def _draw_judge_mini(self, p: QPainter, w: float, h: float, t_ms: float) -> None:
        """判定点上的小菱形（无描边）。单独成方法，便于控制它和中轴线的先后。"""
        js: JudgeStyle = self.th.judge
        if str(getattr(js, "mode", "diamond")) != "diamond":
            return
        if not bool(getattr(js, "mini", False)):
            return
        mini_size = max(0.0, float(getattr(js, "mini_size", 0.45)))
        mini_alpha = max(0.0, min(1.0, float(getattr(js, "mini_alpha", 0.85))))
        if mini_size <= 0.001 or mini_alpha <= 0.001:
            return
        jx = self.judge_x(w)
        n, _dt = self._judge_target(t_ms)
        y = self.lane_y(n.lane, h) if n is not None else h * 0.5
        base_r = 0.5 * float(self.rs.note_size) * self.content_h(h)
        r = base_r * float(js.idle_scale)
        mpath = shape_path(jx, y, r * mini_size, "diamond")
        p.setPen(Qt.NoPen)
        p.setBrush(paint_brush(js.mini_color, mpath.boundingRect(), t_ms, mini_alpha))
        p.drawPath(mpath)
