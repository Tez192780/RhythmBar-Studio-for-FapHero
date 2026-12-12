"""共用工程视图、坐标换算与尺寸计算。"""

from __future__ import annotations

from ..model import Note, RenderSettings
from ..theme import GhostStyle, NoteStyle, Theme


class BarGeometry:
    # ------------------------------------------------------------- 几何计算
    @property
    def rs(self) -> RenderSettings:
        return self.p.render

    @property
    def th(self) -> Theme:
        return self.p.theme

    def judge_x(self, w: float) -> float:
        return w * max(0.05, min(0.95, self.rs.judge_ratio))

    def speed(self, w: float) -> float:
        """像素 / 秒。音符从远端边缘走到判定线正好花 approach_s 秒。"""
        jx = self.judge_x(w)
        span = max(jx, w - jx)
        return span / max(0.05, float(self.rs.approach_s))

    def side_of(self, n: Note) -> int:
        if self.rs.flow == "ltr":
            return -1
        if self.rs.flow == "rtl":
            return 1
        if n.side:
            return 1 if n.side > 0 else -1
        rows = max(1, len(self.th.active_rows()))
        return -1 if (n.lane % max(2, rows)) % 2 == 1 else 1

    def lane_y(self, lane: int, h: float) -> float:
        rows = self.th.active_rows()
        n = len(rows)
        spread = max(0.0, min(0.85, float(self.rs.vspread)))
        if n <= 1 or spread <= 0:
            return h * 0.5
        idx = max(0, min(n - 1, int(lane)))
        step = (h * spread) / (n - 1)
        return h * 0.5 + (idx - (n - 1) / 2.0) * step

    def note_x(self, t_note: float, t_now: float, w: float, side: int = 1,
               post: bool = True) -> float:
        """音符的横向位置。

        过了判定点（t_note < t_now）的按 post_speed 倍率加速离场；
        参考视频里命中后是「嗖」地飞走（实测约 3.8 倍），1.0 则与旧行为一致。
        post=False 用于刻度 / 网格这类「时间尺」：它们保持匀速，不跟着音符飞。
        """
        dt = float(t_note) - float(t_now)
        k = float(self.rs.post_speed) if (post and dt < 0.0) else 1.0
        k = max(0.05, min(20.0, k))
        return self.judge_x(w) + side * dt / 1000.0 * self.speed(w) * k

    def content_h(self, h: float) -> float:
        """内容（音符 / 文字）的尺寸基准高度。

        「条带尺寸」只改画布，不该把 Beat 和字体一起放大，所以内容按
        `120 × content_scale` 的基准画；导出放大到更大的画布时再按比例跟随。
        """
        rs = self.rs
        scale = max(0.2, min(4.0, float(getattr(rs, "content_scale", 1.0))))
        nominal = max(1.0, float(getattr(rs, "height", 120) or 120))
        return float(h) * (120.0 * scale / nominal)

    def note_radius(self, h: float, st: NoteStyle, scale: float = 1.0) -> float:
        return 0.5 * float(self.rs.note_size) * self.content_h(h) * float(st.size) * scale

    def ghost_radius(self, h: float, gs: GhostStyle) -> float:
        """残影大小只由残影自己的设置决定，不继承音符类型的大小。

        与 note_radius 一样按 content_h 缩放：改「内容缩放」时残影要跟着变。
        """
        return 0.5 * float(self.rs.note_size) * self.content_h(h) * float(gs.size)
