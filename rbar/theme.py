"""音符类型外观 / 节奏条样式（底板、判定线、命中后残影）。"""

from __future__ import annotations

import logging
import base64
import copy
import os
from dataclasses import dataclass, field, asdict


# ---------------------------------------------------------------- 皮肤图像嵌入
def _embed_image(path: str) -> str:
    """把皮肤图片读进来，以 data URI 形式返回（工程文件可移植）。

    若路径本身已经是 data URI（嵌入过了），或文件不存在，原样返回。
    """
    if not path or path.startswith("data:"):
        return path
    try:
        with open(os.path.abspath(path), "rb") as f:
            raw = f.read()
        ext = os.path.splitext(path)[1].lower()
        mime = {"png": "image/png", "jpg": "image/jpeg",
                "jpeg": "image/jpeg", "webp": "image/webp",
                "gif": "image/gif"}.get(ext.lstrip("."), "image/png")
        return f"data:{mime};base64," + base64.b64encode(raw).decode()
    except OSError:
        return path

SHAPES = ("diamond", "square", "circle", "bar", "triangle", "star", "cross", "hexagon")
SHAPE_LABELS = {
    "diamond": "菱形",
    "square": "方块",
    "circle": "圆形",
    "bar": "长条",
    "triangle": "三角形",
    "star": "星形",
    "cross": "十字",
    "hexagon": "六边形",
}


@dataclass
class NoteStyle:
    """一种音符类型的外观。key 是稳定标识，name 只是显示名。"""

    key: str = "cyan"
    name: str = "青菱形"
    shape: str = "diamond"
    color: str = "#3fd2ea"
    outline: str = "#141a20"
    outline_w: float = 0.10      # 描边宽度，相对音符直径
    size: float = 1.0            # 相对 render.note_size 的倍率
    glow: float = 0.0            # 0..1 外发光强度
    image: str = ""              # 自定义图像皮肤；空 = 使用 shape
    # 哑铃判定点下，这个类型命中时用哪种反馈动画：
    #   auto = 按 size 自动（大 → B，小 → A）；"A" = 浅下沉（圆点膨胀）；"B" = 深下沉（整体放大+抖动）
    feedback: str = "auto"

    def to_dict(self) -> dict:
        d = asdict(self)
        # 保存时把皮肤图片内容嵌入为 data URI，工程文件可跨机器使用
        if d.get("image"):
            d["image"] = _embed_image(d["image"])
        return d

    @staticmethod
    def from_dict(d: dict) -> "NoteStyle":
        base = NoteStyle()
        for k, v in d.items():
            if hasattr(base, k):
                setattr(base, k, v)
        return base


@dataclass
class PlateStyle:
    """那根「条」的底板。"""

    mode: str = "plate"          # plate | none
    color: str = "#2b1e1a"       # 底色
    alpha: float = 0.30          # 整体不透明度（越低越透，越不挡原视频）
    top_light: float = 0.10      # 顶部提亮
    bottom_shade: float = 0.22   # 底部压暗
    radius: float = 0.0          # 圆角，相对高度（0.5 = 胶囊形）
    margin: float = 0.0          # 内缩，相对高度
    edge_line: float = 0.12      # 上下边缘高光线透明度
    shadow: float = 0.0          # 外阴影强度

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "PlateStyle":
        base = PlateStyle()
        for k, v in d.items():
            if hasattr(base, k):
                setattr(base, k, v)
        return base


@dataclass
class JudgeStyle:
    """中间判定点。"""

    line_alpha: float = 0.16      # 判定竖线透明度
    line_w: float = 0.035         # 判定竖线宽度，相对高度
    flash: bool = True            # 命中时判定菱形染色闪烁
    glow: float = 0.55
    window_ms: float = 90.0       # 判定窗口（前后多少毫秒算“正在打”）
    pulse: bool = True            # 跟随 BPM 的呼吸脉冲
    pulse_strength: float = 0.5
    ring: bool = True             # 命中扩散圈
    # --- 常驻判定菱形（参考图里判定点上那枚灰白菱形）
    mode: str = "diamond"         # diamond（原样式）| dumbbell（哑铃样式，见下方参数）
    idle: bool = True
    idle_color: str = "#e9edf0"   # 常驻颜色（灰白）
    idle_scale: float = 1.06      # 相对音符半径
    shape: str = "diamond"        # 常驻形状
    image: str = ""               # 自定义图像皮肤；空 = 使用 shape
    flash_ms: float = 260.0       # 命中后染色闪烁持续多久
    tint: float = 0.92            # 染色强度 0~1
    glow_radius: float = 1.85     # 光晕半径倍率（× 判定菱形半径）
    idle_alpha: float = 1.0       # 判定菱形整体透明度
    dia_outline_w: float = 0.17   # 判定菱形描边宽度（× 半径，0 = 无描边）
    dia_outline_color: str = ""   # 描边色；空 = 跟随音符类型的描边色
    dia_outline_alpha: float = 1.0  # 描边透明度
    # 小菱形：叠在判定菱形之上、音符之下
    mini: bool = False
    mini_color: str = "#ffffff"
    mini_size: float = 0.45       # 相对判定菱形半径（0 = 不显示）
    mini_alpha: float = 0.85
    dia_below: bool = False       # 判定菱形镜像到横向中轴线下方（仅菱形式）
    # ---------------------------------------------------------------- 哑铃样式
    # mode = "dumbbell" 时启用：上下两个圆点 + 细竖杆 + 沿杆上下滑动的横胶囊。
    # 几何全部以 **Beat 中轴（音符所在的那一行）为原点、相对条高 h** 表达，
    # 所以哑铃天然上下对称；改条带高度时整体等比缩放。
    db_color: str = "#e9edf0"     # 哑铃本体颜色（常驻底色，命中时被音符颜色染）
    db_outline_color: str = ""    # 描边色；空 = 跟随音符类型的描边色
    db_outline_w: float = 1.0     # 描边宽度倍率（0 = 无描边）
    db_outline_alpha: float = 1.0  # 描边透明度
    db_half_len: float = 0.31     # 中轴到上下圆点的距离（= 半个哑铃长度）
    db_scale: float = 1.0         # 整体缩放（圆点、胶囊、杆宽、长度一起放大）
    db_circle_r: float = 0.055    # 圆点半径（参考视频约 0.040，实机觉得偏小故默认调大）
    db_handle_w: float = 0.016    # 竖杆粗细
    db_capsule_w: float = 0.260   # 胶囊宽（实测 52 / 200）
    db_capsule_h: float = 0.100   # 胶囊高（实测 20 / 200）
    db_travel_top: float = 0.85   # 胶囊最高点：中轴往上多少倍 half_len（0.85 → 略低于上圆点）
    db_top_split: bool = False    # 是否给 A/B/C 三种下沉分别设置最高点
    db_top_a: float = 0.85        # A 的最高点（倍 half_len）
    db_top_b: float = 0.85        # B 的最高点
    db_top_c: float = 0.85        # C 的最高点
    db_dip_a: float = 0.77        # A 浅下沉：中轴往下多少倍 half_len（1.0 = 下圆点）
    db_dip_b: float = 1.45        # B 深下沉：穿过下圆点
    db_dip_c: float = 0.50        # C 微下沉：只轻轻下压一点，无任何命中特效
    db_rise_frac: float = 0.71    # 一个节拍周期里「上升」占的比例（实测 0.33s / 0.468s）
    db_fall_ease: float = 0.85    # 下落段缓动指数（<1 = 前段更快）
    db_pop_scale: float = 1.65    # A：命中瞬间圆点膨胀倍率
    db_pop_ms: float = 320.0      # A：圆点膨胀的整段时长（一半渐大 + 一半渐小）
    db_cap_pop: float = 1.16      # 命中瞬间胶囊自身的膨胀倍率（A/B/C 通用，1.0 = 不膨胀）
    db_cap_pop_split: bool = False  # 是否给 A/B/C 分别设置胶囊膨胀倍率
    db_cap_pop_a: float = 1.16    # A 的胶囊膨胀倍率（1.0 = 不膨胀）
    db_cap_pop_b: float = 1.16    # B 的胶囊膨胀倍率
    db_cap_pop_c: float = 1.16    # C 的胶囊膨胀倍率
    db_cap_pop_ms: float = 280.0  # 胶囊膨胀的整段时长（一半渐大 + 一半渐小）
    db_ease_mode: str = "both"    # none = 匀速 | top = 仅最高点缓动 | both = 最高点+最低点都缓动
    db_ease_strength: float = 0.7  # 缓入缓出的强度 0~1
    db_shake_scale: float = 1.12  # B：命中瞬间整体放大倍率
    db_shake_amp: float = 0.025   # B：抖动幅度（相对条高）
    db_shake_hz: float = 30.0     # B：抖动频率（Hz）
    db_shake_dur_ms: float = 600.0  # B：抖动持续时间（衰减到 0 的时长）
    db_shake_ms: float = 320.0    # B：整体放大的整段时长（一半渐大 + 一半渐小）
    db_tint_ramp_ms: float = 140.0  # 变色渐入：命中前多久开始向该 Beat 的颜色过渡
    db_idle_gap_ms: float = 1500.0  # 距下一颗音符超过这么久就停止往复，静止在最高点
    db_idle_in_ms: float = 900.0    # 进入空闲：从最低点慢慢升回最高点所需时间
    db_idle_out_ms: float = 300.0   # 离开空闲：从最高点落到下一拍所需时间（通常比进入快）
    db_idle_glide_ms: float = 400.0  # 旧字段（1.2.0 之前）：同时用于进/出空闲，仅作兼容回退
    db_ring: bool = False         # 命中扩散圈（参考视频里没有，默认关）

    def to_dict(self) -> dict:
        d = asdict(self)
        # 判定点也可能有自定义图像皮肤，同样嵌入
        if d.get("image"):
            d["image"] = _embed_image(d["image"])
        return d

    @staticmethod
    def from_dict(d: dict) -> "JudgeStyle":
        base = JudgeStyle()
        legacy = "db_top_y" in (d or {})      # 1.1.1 接手初版：绝对 y 坐标、非对称
        for k, v in (d or {}).items():
            if hasattr(base, k):
                setattr(base, k, v)
        if legacy:
            # 旧参数是「相对条高的绝对 y」且整体偏下，换算成新的「以中轴 0.5 为原点 / half_len」。
            try:
                top = float(d.get("db_top_y", 0.2575))
                bot = float(d.get("db_bottom_y", 0.875))
                half = max(0.02, (bot - top) / 2.0)
                base.db_half_len = half
                base.db_travel_top = max(0.1, (0.5 - float(d.get("db_travel_top", 0.235))) / half)
                base.db_dip_a = max(0.1, (float(d.get("db_dip_a", 0.74)) - 0.5) / half)
                base.db_dip_b = max(0.2, (float(d.get("db_dip_b", 0.95)) - 0.5) / half)
            except (TypeError, ValueError) as exc:
                logging.warning("旧判定区参数无效，保留默认值：%s", exc)
        return base


@dataclass
class GhostStyle:
    """音符越过判定点之后的样子（图中判定点左边那些灰方块）。"""

    mode: str = "square"          # off | fade | style
    shape: str = "square"
    color: str = "#c9c9c9"
    outline: str = "#141a20"
    alpha: float = 0.9
    size: float = 0.82
    outline_w: float = 1.0        # 灰块描边宽度倍率（× 音符描边宽度，0 = 无描边）
    fade_s: float = 0.55          # 越过判定点后多少秒彻底消失（0 = 不消失）
    delay_ms: float = 0.0         # 命中后先保持原样多久，再变残影（0 = 命中瞬间开始）
    morph_ms: float = 180.0       # 从原音符旋转/渐变到残影形状的过渡时长

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "GhostStyle":
        base = GhostStyle()
        legacy = "morph_ms" not in d
        for k, v in d.items():
            if hasattr(base, k):
                setattr(base, k, v)
        # 旧版默认是 90ms 延迟；这个延迟会让音符越过判定点后才开始变形。
        # 新默认改为命中瞬间开始，读取没有 morph_ms 的旧主题时迁移 90ms 的旧默认值。
        if legacy:
            try:
                if abs(float(base.delay_ms) - 90.0) < 1e-6:
                    base.delay_ms = 0.0
            except (TypeError, ValueError) as exc:
                logging.warning("旧残影参数无效，保留默认值：%s", exc)
        return base


def default_styles() -> dict[str, NoteStyle]:
    return {
        "cyan": NoteStyle("cyan", "青菱形", "diamond", "#3fd2ea", "#141a20", 0.10, 1.0, 0.0),
        "magenta": NoteStyle("magenta", "品红菱形", "diamond", "#ff2d6a", "#141a20", 0.10, 1.0, 0.0),
        "white": NoteStyle("white", "白菱形", "diamond", "#f2f5f7", "#141a20", 0.10, 1.0, 0.0),
        "gray": NoteStyle("gray", "灰方块", "square", "#c9c9c9", "#141a20", 0.10, 0.86, 0.0),
        "amber": NoteStyle("amber", "琥珀菱形", "diamond", "#ffb02e", "#141a20", 0.10, 1.0, 0.0),
        "viol": NoteStyle("viol", "紫菱形", "diamond", "#a86bff", "#141a20", 0.10, 1.0, 0.0),
    }


@dataclass
class AxisStyle:
    """横向中轴线：属于基础设置，无论用哪种判定区样式都会画在画面正中。"""

    enabled: bool = True
    width: float = 0.012          # 线宽，相对条高
    color: str = "#ffffff"
    alpha: float = 0.20
    outline_w: float = 0.0        # 描边宽度（0 = 不描边）
    outline_color: str = "#141a20"
    outline_alpha: float = 0.6

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "AxisStyle":
        base = AxisStyle()
        for k, v in (d or {}).items():
            if hasattr(base, k):
                setattr(base, k, v)
        return base


@dataclass
class FadeSettings:
    """段落之间的淡入淡出。"""

    enabled: bool = True
    ms: float = 400.0            # 整段过渡时长（边界前后各一半）
    scope: str = "judge"         # judge = 仅判定区 | judge_axes = 判定区+横向轴线 | all = 再加音符

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "FadeSettings":
        base = FadeSettings()
        for k, v in (d or {}).items():
            if hasattr(base, k):
                setattr(base, k, v)
        return base


@dataclass
class JudgeSegment:
    """一段时间内的判定区配置。end_ms <= start_ms 表示一直到结尾。"""

    start_ms: float = 0.0
    end_ms: float = 0.0
    style: JudgeStyle = field(default_factory=JudgeStyle)

    def contains(self, t_ms: float) -> bool:
        return float(self.start_ms) <= float(t_ms) < float(self.end_ms)

    def to_dict(self) -> dict:
        return {"start_ms": round(float(self.start_ms), 3),
                "end_ms": round(float(self.end_ms), 3),
                "style": self.style.to_dict()}

    @staticmethod
    def from_dict(d: dict) -> "JudgeSegment":
        return JudgeSegment(float(d.get("start_ms", 0.0) or 0.0),
                            float(d.get("end_ms", 0.0) or 0.0),
                            JudgeStyle.from_dict(d.get("style", {}) or {}))


@dataclass
class Theme:
    styles: dict[str, NoteStyle] = field(default_factory=default_styles)
    order: list[str] = field(default_factory=lambda: ["cyan", "magenta", "gray"])
    plate: PlateStyle = field(default_factory=PlateStyle)
    judge: JudgeStyle = field(default_factory=JudgeStyle)
    ghost: GhostStyle = field(default_factory=GhostStyle)
    axis: AxisStyle = field(default_factory=AxisStyle)
    # 判定区分段：为空 = 全程用 judge 这一套
    segments: list[JudgeSegment] = field(default_factory=list)
    fade: FadeSettings = field(default_factory=FadeSettings)

    # ---------------------------------------------------------------- 便捷访问
    def style(self, key: str) -> NoteStyle:
        s = self.styles.get(key)
        if s is None:
            s = NoteStyle(key=key, name=key)
            self.styles[key] = s
            self.order.append(key)
        return s

    def active_rows(self) -> list[str]:
        """时间轴上的行（=音符类型），顺序即纵向铺开顺序。"""
        rows = [k for k in self.order if k in self.styles]
        return rows or list(self.styles.keys())

    # ---------------------------------------------------------------- 序列化
    def to_dict(self) -> dict:
        return {
            "styles": {k: v.to_dict() for k, v in self.styles.items()},
            "order": list(self.order),
            "plate": self.plate.to_dict(),
            "judge": self.judge.to_dict(),
            "ghost": self.ghost.to_dict(),
            "axis": self.axis.to_dict(),
            "segments": [s.to_dict() for s in self.segments],
            "fade": self.fade.to_dict(),
        }

    @staticmethod
    def from_dict(d: dict) -> "Theme":
        t = Theme()
        styles = d.get("styles")
        if styles:
            t.styles = {k: NoteStyle.from_dict(v) for k, v in styles.items()}
        order = d.get("order")
        if order:
            t.order = [k for k in order if k in t.styles]
        t.plate = PlateStyle.from_dict(d.get("plate", {}))
        t.judge = JudgeStyle.from_dict(d.get("judge", {}))
        t.ghost = GhostStyle.from_dict(d.get("ghost", {}))
        t.axis = AxisStyle.from_dict(d.get("axis", {}))
        t.segments = [JudgeSegment.from_dict(x) for x in (d.get("segments") or [])]
        t.fade = FadeSettings.from_dict(d.get("fade", {}))
        jd = d.get("judge", {}) or {}
        if "db_idle_in_ms" not in jd and "db_idle_glide_ms" in jd:
            old_glide = float(jd.get("db_idle_glide_ms", 400.0) or 0.0)
            t.judge.db_idle_in_ms = old_glide
            t.judge.db_idle_out_ms = old_glide
        return t

    def clone(self) -> "Theme":
        return Theme.from_dict(copy.deepcopy(self.to_dict()))


# ---------------------------------------------------------------------- 预设
PRESETS: dict[str, dict] = {
    "图中样式（暖灰半透明）": {
        "plate": PlateStyle("plate", "#2b1e1a", 0.30, 0.10, 0.22, 0.0, 0.0, 0.12, 0.0).to_dict(),
        "judge": JudgeStyle(0.16, 0.035, True, 1.18, "#ffffff", 0.55, 90.0, True, 0.5, True).to_dict(),
        "ghost": GhostStyle("square", "square", "#c9c9c9", "#141a20", 0.9, 0.82, 0.55).to_dict(),
        "colors": {"cyan": "#3fd2ea", "magenta": "#ff2d6a", "gray": "#c9c9c9"},
    },
    "极简·无底板": {
        "plate": PlateStyle("none", "#000000", 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0).to_dict(),
        "judge": JudgeStyle(0.22, 0.03, True, 1.15, "#ffffff", 0.6, 90.0, True, 0.6, True).to_dict(),
        "ghost": GhostStyle("fade", "square", "#c9c9c9", "#141a20", 0.55, 0.85, 0.28).to_dict(),
        "colors": {"cyan": "#3fd2ea", "magenta": "#ff2d6a", "gray": "#c9c9c9"},
    },
    "霓虹发光": {
        "plate": PlateStyle("plate", "#0b1020", 0.34, 0.14, 0.30, 0.0, 0.0, 0.18, 0.0).to_dict(),
        "judge": JudgeStyle(0.25, 0.03, True, 1.25, "#ffffff", 0.85, 100.0, True, 0.75, True).to_dict(),
        "ghost": GhostStyle("fade", "diamond", "#8fd8ff", "#0b1020", 0.45, 0.8, 0.30).to_dict(),
        "colors": {"cyan": "#33e6ff", "magenta": "#ff2fb0", "gray": "#b9c6d6"},
        "glow": 0.75,
    },
    "深色玻璃": {
        "plate": PlateStyle("plate", "#101418", 0.42, 0.12, 0.26, 0.5, 0.06, 0.16, 0.35).to_dict(),
        "judge": JudgeStyle(0.14, 0.03, True, 1.18, "#ffffff", 0.5, 90.0, True, 0.45, True).to_dict(),
        "ghost": GhostStyle("square", "square", "#8b939c", "#0d1114", 0.75, 0.8, 0.5).to_dict(),
        "colors": {"cyan": "#3fd2ea", "magenta": "#ff2d6a", "gray": "#c9c9c9"},
    },
    "纯白浅色": {
        "plate": PlateStyle("plate", "#ffffff", 0.26, 0.25, 0.06, 0.5, 0.06, 0.35, 0.2).to_dict(),
        "judge": JudgeStyle(0.20, 0.03, True, 1.18, "#ffffff", 0.6, 90.0, True, 0.5, True).to_dict(),
        "ghost": GhostStyle("square", "square", "#6f767c", "#ffffff", 0.7, 0.8, 0.5).to_dict(),
        "colors": {"cyan": "#12b8d8", "magenta": "#ea1a5c", "gray": "#6f767c"},
    },
}


def apply_preset(theme: Theme, name: str) -> None:
    p = PRESETS.get(name)
    if not p:
        return
    theme.plate = PlateStyle.from_dict(p["plate"])
    theme.judge = JudgeStyle.from_dict(p["judge"])
    theme.ghost = GhostStyle.from_dict(p["ghost"])
    glow = float(p.get("glow", 0.0))
    for k, c in p.get("colors", {}).items():
        s = theme.styles.get(k)
        if s is not None:
            s.color = c
        else:
            theme.styles[k] = NoteStyle(k, k, "diamond", c, "#141a20", 0.10, 1.0, glow)
    for k, s in theme.styles.items():
        s.glow = glow if k in p.get("colors", {}) else s.glow
