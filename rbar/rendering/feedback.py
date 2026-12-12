"""判定目标、自动反馈和哑铃运动曲线。"""

from __future__ import annotations

import math
from ..model import Note
from ..theme import JudgeStyle, NoteStyle


class HitFeedback:
    def _judge_target(self, t_ms: float, span: float | None = None) -> tuple[Note | None, float]:
        """找当前“正在被打 / 刚被打到”的音符，返回 (音符, dt)。

        优先选已经命中（0 <= dt <= flash_ms）的音符；否则退而选最近的未来音符。
        原先直接把未来音符也算进“最近”，密集谱面（音符间隔 < flash_ms）会把
        已经命中的音符挤掉，导致判定菱形不闪。

        span 可以调大，让「命中前的渐大」也有目标音符可跟。
        """
        js: JudgeStyle = self.th.judge
        near_span = (float(span) if span else
                     max(float(js.window_ms), float(js.flash_ms)) + 40.0)
        best_hit, best_hit_dt = None, 1e18
        best_future, best_future_dt = None, 1e18
        for n in self.p.chart.near(t_ms, near_span):
            dt = t_ms - n.t
            if 0.0 <= dt <= float(js.flash_ms):
                if dt < best_hit_dt:
                    best_hit, best_hit_dt = n, dt
            elif -near_span <= dt < 0.0:
                if abs(dt) < abs(best_future_dt):
                    best_future, best_future_dt = n, dt
        if best_hit is not None:
            return best_hit, best_hit_dt
        return best_future, best_future_dt

    def _tint_k(self, dt: float) -> float:
        """变色强度：命中前渐入（db_tint_ramp_ms），命中那一帧最浓，之后按 flash_ms 淡出。"""
        js: JudgeStyle = self.th.judge
        ramp = max(1.0, float(getattr(js, "db_tint_ramp_ms", 140.0)))
        fade = max(1.0, float(js.flash_ms))
        if dt < -ramp or dt > fade:
            return 0.0
        if dt < 0.0:
            u = (dt + ramp) / ramp                 # 0 → 1
            return u * u * (3.0 - 2.0 * u)
        return 1.0 - dt / fade

    # --------------------------------------------- 命中脉冲包络（渐大 → 峰值 → 渐小）
    @staticmethod
    def _impact_env(dt: float, total_ms: float, ramp_ms: float | None = None) -> float:
        """命中脉冲：dt=0（命中那一帧）为峰值 1.0。

        渐大段长度 = ramp_ms（默认 total/2），由调用方夹到「不超过下落时长」，
        所以膨胀时长确实决定"什么时候开始变大"，同时峰值仍稳稳落在最低点。
        """
        total = float(total_ms or 0.0)
        if total <= 0.0:
            return 0.0
        decay = total * 0.5
        ramp = float(ramp_ms) if ramp_ms is not None else decay
        ramp = max(1.0, ramp)
        if dt < 0.0:
            if dt <= -ramp:
                return 0.0
            u = (dt + ramp) / ramp                      # 0 → 1 逐渐接近命中
            return u * u * (3.0 - 2.0 * u)              # smoothstep：渐大
        if dt >= decay:
            return 0.0
        u = dt / decay
        return (1.0 - u) ** 1.6                         # 渐小

    # ------------------------------------------------------- 哑铃判定点（新样式）
    def _feedback_kind(self, st: NoteStyle | None) -> str:
        """这个音符类型在哑铃判定点上用 A（浅）/ B（深）/ C（微）反馈。

        auto = 按尺寸给个建议：明显比默认大（size ≥ 1.2）用 B，否则 A。
        尺寸只是默认建议，用户可以在「音符类型」面板里对每种类型手动指定。
        """
        if st is None:
            return "A"
        want = str(getattr(st, "feedback", "auto") or "auto").upper()
        if want in ("A", "B", "C"):
            return want
        return "B" if float(getattr(st, "size", 1.0)) >= 1.2 else "A"

    def _anchor_notes(self, t_ms: float) -> tuple[Note | None, Note | None]:
        """当前时间前后最近的两颗音符（用于把胶囊相位锚在「Beat 到达」上）。"""
        prev_note = next_note = None
        for n in self.p.chart.near(t_ms, 6000.0):
            if n.t <= t_ms:
                if prev_note is None or n.t > prev_note.t:
                    prev_note = n
            else:
                if next_note is None or n.t < next_note.t:
                    next_note = n
        return prev_note, next_note

    def _judge_phase(self, t_ms: float) -> tuple[float, Note | None, Note | None, bool]:
        """返回 (相位 0..1, 上一颗音符, 下一颗音符, 是否静止)。

        相位 0 = 上一颗音符刚到达判定点（胶囊最低点），相位 1 = 下一颗到达。
        锚在音符上而不是音频拍网格上：这样「最低点 = Beat 到达」永远成立。
        没有上一颗 / 没有下一颗 / 两颗间隔超过 db_idle_gap_ms 时返回静止，
        长条不再空转往复（参考视频里没有 Beat 的段落也没有这种运动）。
        """
        js: JudgeStyle = self.th.judge
        prev_note, next_note = self._anchor_notes(t_ms)
        gap_ms = max(50.0, float(getattr(js, "db_idle_gap_ms", 1500.0)))
        if prev_note is None:
            return 0.0, None, next_note, True          # 还没到第一颗 Beat
        if next_note is None:
            return 0.0, prev_note, None, True          # 后面再也没有 Beat
        span = float(next_note.t) - float(prev_note.t)
        if span <= 0.0 or span > gap_ms:
            return 0.0, prev_note, next_note, True     # 间隔太长：停住
        return (t_ms - prev_note.t) / span, prev_note, next_note, False

    def _top_mult(self, note: Note | None) -> float:
        """胶囊最高点（倍 half_len）。开启「分模式最高点」后按该音符的 A/B/C 取各自的值。"""
        js: JudgeStyle = self.th.judge
        base = max(0.05, float(getattr(js, "db_travel_top", 0.85)))
        if not bool(getattr(js, "db_top_split", False)) or note is None:
            return base
        st = self.th.styles.get(note.type)
        if st is None:
            return base
        kind = self._feedback_kind(st).lower()
        return max(0.05, float(getattr(js, f"db_top_{kind}", base)))

    def _dip_mult(self, note: Note | None) -> float:
        """某颗音符对应的下沉深度（单位 = half_len 的倍数）。"""
        js: JudgeStyle = self.th.judge
        if note is None:
            return float(getattr(js, "db_dip_a", 0.77))
        st = self.th.styles.get(note.type)
        if st is None:
            st = NoteStyle(key=note.type, name=note.type)
        kind = self._feedback_kind(st)
        if kind == "B":
            return float(getattr(js, "db_dip_b", 1.45))
        if kind == "C":
            return float(getattr(js, "db_dip_c", 0.50))
        return float(getattr(js, "db_dip_a", 0.77))

    def _dumbbell_geometry(self, h: float) -> tuple[float, float, float, float, float]:
        """返回 (中轴 y, 上圆 y, 下圆 y, 圆点半径, half_len 像素)。"""
        js: JudgeStyle = self.th.judge
        scale = max(0.2, float(getattr(js, "db_scale", 1.0)))
        cy = h * 0.5
        half_px = max(1.0, float(getattr(js, "db_half_len", 0.31)) * h * scale)
        return cy, cy - half_px, cy + half_px, max(1.0, float(
            getattr(js, "db_circle_r", 0.040)) * h * scale), half_px

    @staticmethod
    def _idle_ms(js, which: str) -> float:
        """空闲滑行时长：which = "in"（升回最高点）/ "out"（落向下一拍）。

        旧工程只有 db_idle_glide_ms，两个方向都回退到它。
        """
        key = "db_idle_in_ms" if which == "in" else "db_idle_out_ms"
        v = getattr(js, key, None)
        if v is None:
            v = getattr(js, "db_idle_glide_ms", 400.0)
        return max(0.0, float(v))

    def _capsule_ynorm(self, t_ms: float) -> float:
        """胶囊中心高度（相对条高）。缓升 + 加速下落，Beat 到达时正好在最低点。

        进出空闲（前面/后面没有 Beat、或间隔太长）时不跳变：
        在 db_idle_glide_ms 内平滑滑向最高点，或从最高点平滑落向「即将到来的那一拍」。
        """
        js: JudgeStyle = self.th.judge
        frac, prev_note, next_note, idle = self._judge_phase(t_ms)
        half = max(0.01, float(getattr(js, "db_half_len", 0.31))
                   * max(0.2, float(getattr(js, "db_scale", 1.0))))

        def top_of(note: Note | None) -> float:
            return 0.5 - self._top_mult(note) * half

        def dip(note: Note | None) -> float:
            return 0.5 + self._dip_mult(note) * half

        if idle:
            rest = top_of(prev_note if prev_note is not None else next_note)
            # 平滑过渡：刚过完一颗 → 从最低点升回最高点（慢，db_idle_in_ms）；
            # 快要来下一颗 → 从最高点落下去（快，db_idle_out_ms）。
            glide_in = self._idle_ms(js, "in")
            glide_out = self._idle_ms(js, "out")
            if prev_note is not None and glide_in > 0.0:
                since = t_ms - float(prev_note.t)
                if 0.0 <= since < glide_in:
                    u = since / glide_in
                    return dip(prev_note) + (rest - dip(prev_note)) * (u * u * (3.0 - 2.0 * u))
            if next_note is not None and glide_out > 0.0:
                left = float(next_note.t) - t_ms
                if 0.0 <= left < glide_out:
                    u = 1.0 - left / glide_out
                    return rest + (dip(next_note) - rest) * (u * u * (3.0 - 2.0 * u))
            return rest

        mode = str(getattr(js, "db_ease_mode", "both") or "both").lower()
        strength = max(0.0, min(1.0, float(getattr(js, "db_ease_strength", 0.7))))
        slow_top = mode in ("top", "both")          # 最高点缓入缓出
        slow_bottom = mode == "both"                # 最低点（命中处）也缓入缓出

        rise = max(0.05, min(0.95, float(getattr(js, "db_rise_frac", 0.71))))
        if frac < rise:
            top = top_of(prev_note)                           # 上升段用这一颗对应的最高点
            d = dip(prev_note)                                # 刚从最低点往上走
            u = frac / rise
            k = self._ease(u, at_start=slow_bottom, at_end=slow_top, strength=strength)
            return d + (top - d) * k
        top = top_of(next_note)                               # 下落段用下一颗对应的最高点
        d = dip(next_note)                                    # 正在砸向下一颗
        u = (frac - rise) / (1.0 - rise)
        k = self._ease(u, at_start=slow_top, at_end=slow_bottom, strength=strength)
        return top + (d - top) * k

    @staticmethod
    def _ease(u: float, *, at_start: bool, at_end: bool, strength: float) -> float:
        """把 0→1 的进度 u 做缓动整形；at_start/at_end 表示该端点处速度为 0。

        strength 是"往缓动方向混合多少"：0 = 完全线性（匀速），1 = 完全缓动。
        """
        u = max(0.0, min(1.0, float(u)))
        k = max(0.0, min(1.0, float(strength)))
        if at_start and at_end:
            shaped = u * u * (3.0 - 2.0 * u)          # smoothstep：两端都停一下
        elif at_end:
            shaped = 1.0 - (1.0 - u) ** 2.2           # ease-out：快到终点时减速
        elif at_start:
            shaped = u ** 2.2                         # ease-in：起步时加速
        else:
            shaped = u
        return u + (shaped - u) * k

    def _cap_pop_mult(self, st: NoteStyle | None) -> float:
        """胶囊膨胀倍率：默认统一值；开启「分模式」后按该音符的 A/B/C 取各自的值。"""
        js: JudgeStyle = self.th.judge
        base = max(1.0, float(getattr(js, "db_cap_pop", 1.16)))
        if not bool(getattr(js, "db_cap_pop_split", False)) or st is None:
            return base
        kind = self._feedback_kind(st).lower()
        return max(1.0, float(getattr(js, f"db_cap_pop_{kind}", base)))

    def _dumbbell_feedback(self, st: NoteStyle | None, dt: float, h: float,
                           hit: bool, ramp: float | None = None,
                           dense: float = 1.0) -> tuple[float, float, float, float, float]:
        """命中形变：(圆点膨胀, 整体缩放, x 偏移, y 偏移, 胶囊膨胀)。

        三者都用同一个"命中脉冲"包络：命中那一帧最大，之前渐大、之后渐小。
        ramp 控制渐大段长度（由膨胀时长决定，并被夹到不超过下落时长）。
        dense（0~1）用来抑制密集节拍下抖动的叠加：间隔越短，抖动越弱。
        A：圆点膨胀；B：整体放大 + 颤抖；C：只有胶囊膨胀。
        """
        js: JudgeStyle = self.th.judge
        if not hit:
            return 1.0, 1.0, 0.0, 0.0, 1.0

        kind = self._feedback_kind(st)
        # 胶囊膨胀：A/B/C 都有（倍率可分别设置，1.0 = 不膨胀）
        cap_env = self._impact_env(dt, float(getattr(js, "db_cap_pop_ms", 280.0)), ramp)
        cap_mult = self._cap_pop_mult(st)
        cap_pop = 1.0 + (cap_mult - 1.0) * cap_env

        if kind == "C":
            # 微下沉：只保留胶囊膨胀，不膨胀圆点、不整体放大、也不抖
            return 1.0, 1.0, 0.0, 0.0, cap_pop

        if kind == "A":
            env = self._impact_env(dt, float(getattr(js, "db_pop_ms", 320.0)), ramp)
            pop = 1.0 + (float(getattr(js, "db_pop_scale", 1.65)) - 1.0) * env
            return pop, 1.0, 0.0, 0.0, cap_pop

        total = float(getattr(js, "db_shake_ms", 320.0))
        env = self._impact_env(dt, total, ramp)
        scale = 1.0 + (float(getattr(js, "db_shake_scale", 1.12)) - 1.0) * env
        amp = 0.0
        shake_dur = float(getattr(js, "db_shake_dur_ms", 600.0))
        if dt >= 0.0 and shake_dur > 0.0:
            u = min(1.0, dt / shake_dur)
            amp = (float(getattr(js, "db_shake_amp", 0.025)) * h
                   * (1.0 - u) ** 1.5 * max(0.0, min(1.0, dense)))
        ph = 2.0 * math.pi * float(getattr(js, "db_shake_hz", 30.0)) * dt / 1000.0
        return 1.0, scale, amp * math.sin(ph), amp * 0.55 * math.sin(ph * 1.7 + 0.9), cap_pop
