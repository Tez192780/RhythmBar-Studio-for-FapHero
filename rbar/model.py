"""工程数据模型：音符 / 谱面 / 渲染设置 / 导出设置 / 工程 / 撤销栈。"""

from __future__ import annotations

import copy
import json
import math
import os
import uuid
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, asdict, field

from .storage import write_json
from .theme import Theme
from .timing import BpmSegment, TimeMap

PROJECT_EXT = ".rbarproj"


# --------------------------------------------------------------------- 音符
@dataclass(eq=False)          # 用对象身份做相等/哈希：选中集合靠它
class Note:
    t: float                    # 毫秒
    type: str = "cyan"
    lane: int = 0               # 时间轴行号（= 类型行），渲染时决定纵向位置
    dur: float = 0.0            # 长条时长（毫秒），0 = 单点
    side: int = 0               # 0 自动 / -1 左 / +1 右（双侧汇聚模式用）
    clip_id: str = ""           # 所属音频片段；空 = 旧工程/未绑定

    @property
    def end(self) -> float:
        return self.t + self.dur

    def values(self) -> tuple:
        # History keeps exact values, unlike the rounded project file format.
        return self.t, self.type, self.lane, self.dur, self.side, self.clip_id

    def to_dict(self) -> dict:
        d = {"t": round(float(self.t), 4), "type": self.type, "lane": int(self.lane)}
        if self.dur:
            d["dur"] = round(float(self.dur), 4)
        if self.side:
            d["side"] = int(self.side)
        if self.clip_id:
            d["clip_id"] = self.clip_id
        return d

    @staticmethod
    def from_dict(d: dict) -> "Note":
        return Note(
            float(d.get("t", 0.0)),
            str(d.get("type", "cyan")),
            int(d.get("lane", 0)),
            float(d.get("dur", 0.0)),
            int(d.get("side", 0)),
            str(d.get("clip_id", "") or ""),
        )


# --------------------------------------------------------------------- 谱面
class Chart:
    def __init__(self, timemap: TimeMap | None = None):
        self.timemap = timemap or TimeMap()
        self.notes: list[Note] = []
        self._times: list[float] = []
        self.last_end = 0.0
        self.max_dur: float = 0.0        # 缓存：渲染时判断可见区间用

    # ------------------------------------------------------------- 增删改查
    def sort(self) -> None:
        self.notes.sort(key=lambda n: (n.t, n.lane))
        self.reindex()

    def reindex(self) -> None:
        """Rebuild derived data when the caller already guarantees sorted order."""
        self._times = [n.t for n in self.notes]
        self.refresh_bounds()

    def refresh_bounds(self) -> None:
        self.max_dur = max((n.dur for n in self.notes), default=0.0)
        self.last_end = max((n.t + n.dur for n in self.notes), default=0.0)

    def count_range(self, start: float, end: float | None = None) -> int:
        """半开区间 [start, end)，开放尾段包括最后一颗音符。"""
        right = len(self.notes) if end is None else bisect_left(self._times, end)
        return max(0, right - bisect_left(self._times, start))

    def add(self, note: Note) -> Note:
        idx = bisect_left(self.notes, (note.t, note.lane), key=lambda n: (n.t, n.lane))
        self.last_end = max(self.last_end, note.end) if self.notes else note.end
        self.notes.insert(idx, note)
        self._times.insert(idx, note.t)
        if note.dur > self.max_dur:
            self.max_dur = note.dur
        return note

    def add_many(self, notes: list[Note]) -> None:
        self.notes.extend(notes)
        self.sort()

    def remove_many(self, notes: list[Note] | set[Note]) -> int:
        remove = set(notes)
        before = len(self.notes)
        self.notes = [n for n in self.notes if n not in remove]
        self.reindex()
        return before - len(self.notes)

    def index_of(self, note: Note) -> int:
        for i in range(bisect_left(self._times, note.t), bisect_right(self._times, note.t)):
            if self.notes[i] is note:
                return i
        return -1

    def in_range(self, t0: float, t1: float) -> list[Note]:
        """返回时间落在 [t0, t1] 内的音符（按时间排序）。"""
        i0 = bisect_left(self._times, t0)
        i1 = bisect_right(self._times, t1)
        return self.notes[i0:i1]

    def near(self, t: float, window_ms: float) -> list[Note]:
        return self.in_range(t - window_ms, t + window_ms)

    def count_before(self, t: float) -> int:
        """时间 t（含）之前有多少音符 —— 角落实时 Beat 计数用。"""
        return bisect_right(self._times, float(t))

    def find_at(self, t: float, lane: int, tol_ms: float) -> Note | None:
        best, best_d = None, tol_ms
        for n in self.near(t, tol_ms):
            if n.lane != lane:
                continue
            d = abs(n.t - t)
            if d <= best_d:
                best, best_d = n, d
        return best

    def bounds(self) -> tuple[float, float]:
        if not self.notes:
            return (self.timemap.start_ms(), self.timemap.start_ms() + 4000.0)
        return self.notes[0].t, self.last_end

    def __len__(self) -> int:
        return len(self.notes)

    # --------------------------------------------------------------- BPM
    @property
    def segments(self) -> list[BpmSegment]:
        return self.timemap.segments

    @property
    def offset_ms(self) -> float:
        return self.timemap.offset_ms

    def set_offset(self, offset_ms: float) -> None:
        self.timemap.set_segments(list(self.timemap.segments), offset_ms)

    def set_segments(self, segs: list[BpmSegment], offset_ms: float | None = None) -> None:
        self.timemap.set_segments(segs, offset_ms)

    def add_segment(self, time_ms: float, bpm: float) -> None:
        segs = [s for s in self.timemap.segments if abs(s.time_ms - time_ms) > 1e-6]
        segs.append(BpmSegment(time_ms, bpm))
        self.timemap.set_segments(segs, self.timemap.offset_ms)

    def remove_segment(self, index: int) -> None:
        segs = list(self.timemap.segments)
        if 0 <= index < len(segs) and len(segs) > 1 and index > 0:
            segs.pop(index)
            self.timemap.set_segments(segs, self.timemap.offset_ms)

    # ------------------------------------------------------------- 序列化
    def to_dict(self) -> dict:
        return {"timemap": self.timemap.to_dict(), "notes": [n.to_dict() for n in self.notes]}

    @staticmethod
    def from_dict(d: dict) -> "Chart":
        c = Chart(TimeMap.from_dict(d.get("timemap", {})))
        c.notes = [Note.from_dict(x) for x in d.get("notes", [])]
        c.sort()
        return c

    def clone(self) -> "Chart":
        return Chart.from_dict(copy.deepcopy(self.to_dict()))


# ----------------------------------------------------------------- 渲染设置
@dataclass
class StatSegment:
    """Beats 统计用的分段（只管统计，不影响判定区分段）。end<=start 表示到结尾。"""

    start_ms: float = 0.0
    end_ms: float = 0.0

    def to_dict(self) -> dict:
        return {"start_ms": round(float(self.start_ms), 3),
                "end_ms": round(float(self.end_ms), 3)}

    @staticmethod
    def from_dict(d: dict) -> "StatSegment":
        return StatSegment(float(d.get("start_ms", 0.0) or 0.0),
                           float(d.get("end_ms", 0.0) or 0.0))


@dataclass
class RenderSettings:
    width: int = 1920
    height: int = 120
    flow: str = "rtl"            # rtl | ltr | converge
    approach_s: float = 1.0      # 音符从边缘走到判定线的时间
    note_size: float = 0.46      # 音符直径 / 条高
    vspread: float = 0.0         # 多行音符纵向铺开程度 0..0.8
    ticks: str = "off"           # off | beat | bar
    tick_alpha: float = 0.22
    judge_ratio: float = 0.5     # 判定点横向位置（0.5 = 正中）
    hide_before: float = 0.0     # 提前隐藏（毫秒，0=不隐藏，走到底自然出画）
    # 内容缩放：音符 / 文字这类"内容"的尺寸基准。1.0 = 按 120px 高的基准尺寸，
    # 所以调「条带尺寸」只会换画布、不会把 Beat 和字体一起放大。
    content_scale: float = 1.0
    # 判定点之后的速度倍率：1 = 与判定点前同速；>1 = 过了判定点加速离场
    # （参考视频里音符命中后是「嗖」地一下飞走，约 3.8 倍）
    post_speed: float = 1.0
    # 角落水印文字（空 = 不显示）
    watermark_text: str = ""
    watermark_pos: str = "bottom_left"    # 四角
    watermark_size: float = 0.14          # 字号，相对条高
    watermark_color: str = "#ffffff"
    watermark_alpha: float = 0.55
    # 角落实时 Beat 计数
    beat_counter: bool = False
    beat_counter_pos: str = "bottom_right"   # 旧版四角位置（新工程用下面的 X/Y）
    beat_counter_size: float = 0.14
    beat_counter_color: str = "#ffffff"
    beat_counter_alpha: float = 0.92
    beat_counter_mode: str = "notes"      # notes = 已命中音符数；beats = 按 BPM 的拍号
    beat_counter_label: str = "BEAT"
    beat_counter_x: float = 0.94          # 位置，0~1（相对条带宽/高，作为文本中心）
    beat_counter_y: float = 0.90
    beat_counter_show_phase: bool = False  # 在 Beats 前面加 "Phase N"
    beat_counter_display: str = "total"    # total | segment | both（分段时显示哪种）
    # Beats 统计用的分段（与判定区分段无关）
    stat_segments: list[StatSegment] = field(default_factory=list)
    # 可视化进度条
    progress_bar: bool = False
    progress_w: float = 400.0             # 像素（按内容缩放）
    progress_h: float = 40.0
    progress_x: float = 0.5               # 中心点，0~1
    progress_y: float = 0.88
    progress_round: bool = True           # 圆角（半径 = 高度一半）
    progress_opacity: float = 0.85        # 整体透明度
    progress_fill: str = "#5ad1ff"
    progress_border_w: float = 0.02       # 相对高度
    progress_border_color: str = "#ffffff"
    progress_border_alpha: float = 0.8
    progress_mode: str = "beats"          # time | beats | seg_time | seg_beats

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "RenderSettings":
        base = RenderSettings()
        for k, v in (d or {}).items():
            if k == "stat_segments":
                continue                      # 嵌套对象单独反序列化
            if hasattr(base, k):
                setattr(base, k, v)
        segs = (d or {}).get("stat_segments")
        if isinstance(segs, list):
            base.stat_segments = [StatSegment.from_dict(x) for x in segs
                                  if isinstance(x, dict)]
        # 1.2.0 之前只有四角位置（beat_counter_pos），没有 x/y。
        # 旧工程里若没有显式的 x/y，就把四角换算成坐标，保持原来的位置。
        dd = d or {}
        if "beat_counter_x" not in dd and "beat_counter_pos" in dd:
            base.beat_counter_x, base.beat_counter_y = _corner_to_xy(
                str(dd.get("beat_counter_pos") or "bottom_right"))
        return base



def _corner_to_xy(pos: str) -> tuple[float, float]:
    """把旧版四角位置换算成 (x, y) 相对坐标（渲染器按 x 自动左右对齐）。"""
    table = {
        "bottom_left": (0.04, 0.90),
        "bottom_right": (0.94, 0.90),
        "top_left": (0.04, 0.10),
        "top_right": (0.94, 0.10),
    }
    return table.get(str(pos or "").strip().lower(), (0.94, 0.90))


# ----------------------------------------------------------------- 导出设置
FORMATS = {
    "mov_qtrle": "MOV · QuickTime 动画 RLE（透明，剪映友好，体积中等，推荐）",
    "webm_vp9": "WebM · VP9 alpha（透明，体积最小，兼容性一般）",
    "mov_prores": "MOV · ProRes 4444（透明，PR/AE/达芬奇最稳，体积很大）",
    "webm_vp8": "WebM · VP8 alpha（兼容老一点的解码器）",
    "png_seq": "PNG 序列（透明，最保险，体积很大）",
    "mp4_black": "MP4 · 黑底（无透明，剪辑里用「滤色/变亮」混合模式去黑）",
}


@dataclass
class ExportSettings:
    fmt: str = "mov_qtrle"
    fps: int = 30
    width: int = 1920
    height: int = 120
    supersample: int = 2         # 1/2/3 倍超采样抗锯齿
    quality: str = "balanced"    # fast | balanced | high
    range_mode: str = "song"     # song（整首）| notes（最后音符后留白）| custom
    t_start: float = 0.0         # 毫秒
    t_end: float = 0.0           # 毫秒（0 = 自动）
    padding_ms: float = 1200.0
    background: str = "transparent"   # transparent | black | white | color
    bg_color: str = "#000000"
    bar_valign: str = "center"        # 整帧导出时条带的垂直位置 top|center|bottom
    output: str = ""
    open_after: bool = True

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "ExportSettings":
        base = ExportSettings()
        for k, v in (d or {}).items():
            if hasattr(base, k):
                setattr(base, k, v)
        return base


# --------------------------------------------------------------------- 特效
EFFECT_KINDS = {
    "flash": "全屏闪白",
    "burst": "判定点扩散",
    "shake": "画面震动",
    "glow": "发光脉冲",
    "stripe": "横向扫光",
}

EFFECT_DEFAULT_DUR = {
    "flash": 200.0,
    "burst": 420.0,
    "shake": 320.0,
    "glow": 380.0,
    "stripe": 340.0,
}


@dataclass(eq=False)
class EffectSpec:
    """一条特效：种类 + 时长 + 强度 + 颜色。"""

    kind: str = "flash"
    dur_ms: float = 200.0
    intensity: float = 1.0
    color: str = "#ffffff"

    def label(self) -> str:
        return EFFECT_KINDS.get(self.kind, self.kind)

    def to_dict(self) -> dict:
        return {"kind": self.kind, "dur_ms": round(float(self.dur_ms), 2),
                "intensity": round(float(self.intensity), 3), "color": self.color}

    @staticmethod
    def from_dict(d: dict) -> "EffectSpec":
        kind = str(d.get("kind", "flash") or "flash")
        return EffectSpec(
            kind,
            float(d.get("dur_ms", EFFECT_DEFAULT_DUR.get(kind, 220.0)) or 0.0),
            float(d.get("intensity", 1.0) if d.get("intensity") is not None else 1.0),
            str(d.get("color", "#ffffff") or "#ffffff"),
        )


@dataclass(eq=False)
class EffectCue:
    """时间轴上的一个特效点，可以叠多条特效。"""

    t: float = 0.0
    specs: list = field(default_factory=list)

    def __post_init__(self):
        if not self.specs:
            self.specs = [EffectSpec()]

    @property
    def dur_ms(self) -> float:
        return max([max(1.0, float(s.dur_ms)) for s in self.specs] or [1.0])

    def label(self) -> str:
        return " + ".join(s.label() for s in self.specs) or "特效"

    def active(self, t_ms: float) -> bool:
        dt = float(t_ms) - float(self.t)
        return 0.0 <= dt < self.dur_ms

    def to_dict(self) -> dict:
        return {"t": round(float(self.t), 3),
                "specs": [s.to_dict() for s in self.specs]}

    @staticmethod
    def from_dict(d: dict) -> "EffectCue":
        cue = EffectCue(float(d.get("t", 0.0) or 0.0), [])
        specs = [EffectSpec.from_dict(x) for x in (d.get("specs") or []) if isinstance(x, dict)]
        if specs:
            cue.specs = specs
        return cue


# --------------------------------------------------------------------- 工程
@dataclass(eq=False)
class MediaClip:
    """一段独立媒体（视频或音频），可以单独移动、切分。

    音频片段的 timemap 使用“源文件时间”：0 = 源文件开头；
    画到总时间轴时用 offset_ms + (source - src_start_ms) 换算。
    """

    path: str = ""
    kind: str = "audio"          # audio | video
    offset_ms: float = 0.0       # 在时间轴上的起点
    src_start_ms: float = 0.0    # 从源文件的哪一刻开始取
    duration_ms: float = 0.0     # 取多长（0 = 取到源结尾）
    name: str = ""
    has_audio: bool = True       # 仅视频用于兼容旧工程；新视频片段为 False
    id: str = ""
    link_id: str = ""            # 视频 + 分离音频用同一个链接组
    timemap: TimeMap = field(default_factory=TimeMap)

    def __post_init__(self):
        if not self.id:
            self.id = uuid.uuid4().hex[:10]

    @property
    def label(self) -> str:
        return self.name or os.path.basename(self.path)

    def end_ms(self) -> float:
        return self.offset_ms + self.duration_ms

    def source_end_ms(self) -> float:
        return self.src_start_ms + self.duration_ms

    def contains_time(self, ms: float, pad: float = 0.0) -> bool:
        return (self.offset_ms - pad <= float(ms)
                <= self.offset_ms + self.duration_ms + pad)

    def source_to_timeline(self, source_ms: float) -> float:
        return self.offset_ms + (float(source_ms) - self.src_start_ms)

    def timeline_to_source(self, timeline_ms: float) -> float:
        return self.src_start_ms + (float(timeline_ms) - self.offset_ms)

    def linked_clips(self, clips: list["MediaClip"]) -> list["MediaClip"]:
        if not self.link_id:
            return [self]
        return [c for c in clips if c is self or (c.link_id and c.link_id == self.link_id)]

    def clone(self) -> "MediaClip":
        d = self.to_dict()
        d["id"] = uuid.uuid4().hex[:10]
        return MediaClip.from_dict(d)

    def to_dict(self) -> dict:
        return {
            "path": self.path, "kind": self.kind, "offset_ms": round(self.offset_ms, 3),
            "src_start_ms": round(self.src_start_ms, 3),
            "duration_ms": round(self.duration_ms, 3),
            "name": self.name, "has_audio": bool(self.has_audio),
            "id": self.id, "link_id": self.link_id,
            "timemap": self.timemap.to_dict(),
        }

    @staticmethod
    def from_dict(d: dict) -> "MediaClip":
        c = MediaClip(path=str(d.get("path", "") or ""),
                      kind=str(d.get("kind", "audio") or "audio"),
                      offset_ms=float(d.get("offset_ms", 0.0) or 0.0),
                      src_start_ms=float(d.get("src_start_ms", 0.0) or 0.0),
                      duration_ms=float(d.get("duration_ms", 0.0) or 0.0),
                      name=str(d.get("name", "") or ""),
                      has_audio=bool(d.get("has_audio", True)),
                      id=str(d.get("id", "") or ""),
                      link_id=str(d.get("link_id", "") or ""))
        c.timemap = TimeMap.from_dict(d.get("timemap", {}))
        return c


class Project:
    def __init__(self):
        self.chart = Chart()
        self.theme = Theme()
        self.render = RenderSettings()
        self.export = ExportSettings()
        self.effects: list[EffectCue] = []   # 特效轨道上的时间点
        self.audio_path: str = ""      # 兼容旧工程：= 第一个音频片段
        self.video_path: str = ""      # 兼容旧工程：= 第一个视频片段
        self.clips: list[MediaClip] = []
        self.audio_duration_ms: float = 0.0
        self.path: str = ""
        self._clip_cache_key = None
        self._effect_key = None

    # --------------------------------------------------------- 特效辅助
    def sort_effects(self) -> None:
        self.effects.sort(key=lambda c: float(c.t))
        self._effect_key = None

    def invalidate_effects(self) -> None:
        self._effect_key = None

    def visible_effects(self, t_ms: float):
        key = (id(self.effects), len(self.effects))
        if self._effect_key != key:
            self._effect_order = sorted(self.effects, key=lambda c: c.t)
            self._effect_times = [c.t for c in self._effect_order]
            self._effect_span = max((c.dur_ms for c in self.effects), default=0.0)
            self._effect_key = key
        lo = bisect_left(self._effect_times, t_ms - self._effect_span)
        hi = bisect_right(self._effect_times, t_ms)
        return self._effect_order[lo:hi]

    def effect_cues_at(self, t_ms: float, pad: float = 0.0) -> list[EffectCue]:
        return [c for c in self.effects
                if c.t - pad <= float(t_ms) < c.t + c.dur_ms + pad]

    # --------------------------------------------------------- 片段辅助
    def invalidate_clips(self) -> None:
        """片段就地移动、调整长度或更换 ID 后调用。"""
        self._clip_cache_key = None

    def _index_clips(self) -> None:
        key = (id(self.clips), len(self.clips))
        if key == self._clip_cache_key:
            return
        ordered = sorted(self.clips, key=lambda c: (c.offset_ms, c.id))
        self._audio = [c for c in ordered if c.kind == "audio"]
        self._video = [c for c in ordered if c.kind == "video"]
        self._by_id = {c.id: c for c in ordered}
        self._media_end = max((c.end_ms() for c in ordered), default=0.0)
        self._clip_cache_key = key

    def sync_media_paths(self) -> None:
        self.invalidate_clips()
        self.audio_path = self.audio_clips[0].path if self.audio_clips else ""
        self.video_path = self.video_clips[0].path if self.video_clips else ""

    @property
    def audio_clips(self) -> list[MediaClip]:
        self._index_clips()
        return self._audio

    @property
    def video_clips(self) -> list[MediaClip]:
        self._index_clips()
        return self._video

    def clip_by_id(self, clip_id: str) -> MediaClip | None:
        self._index_clips()
        return self._by_id.get(clip_id)

    def clip_at(self, ms: float, kind: str = "audio") -> MediaClip | None:
        for c in self.clips:
            if c.kind == kind and c.contains_time(ms):
                return c
        return None

    def audio_clip_at(self, ms: float) -> MediaClip | None:
        return self.clip_at(ms, "audio")

    def video_clip_at(self, ms: float) -> MediaClip | None:
        return self.clip_at(ms, "video")

    def nearest_audio_clip(self, ms: float) -> MediaClip | None:
        clips = self.audio_clips
        if not clips:
            return None
        return min(clips, key=lambda c: min(abs(ms - c.offset_ms),
                                           abs(ms - c.end_ms())))

    def timemap_at(self, ms: float) -> TimeMap:
        c = self.audio_clip_at(ms)
        return c.timemap if c is not None else self.chart.timemap

    def linked_clips(self, clip: MediaClip) -> list[MediaClip]:
        return clip.linked_clips(self.clips)

    def linked_group(self, clip: MediaClip) -> list[MediaClip]:
        return clip.linked_clips(self.clips)

    def notes_of_clip(self, clip_id: str) -> list[Note]:
        return [n for n in self.chart.notes if n.clip_id == clip_id]

    def notes_in_clip_range(self, clip: MediaClip) -> list[Note]:
        return [n for n in self.chart.notes
                if n.clip_id == clip.id and clip.contains_time(n.t, 0.6)]

    def nearest_note_clip(self, ms: float) -> MediaClip | None:
        """旧工程音符归属：优先包含它的片段，否则最近的音频片段。"""
        c = self.audio_clip_at(ms)
        return c or self.nearest_audio_clip(ms)

    def audio_end_ms(self) -> float:
        return max((c.end_ms() for c in self.audio_clips), default=0.0)

    def video_end_ms(self) -> float:
        return max((c.end_ms() for c in self.video_clips), default=0.0)

    def media_end_ms(self) -> float:
        self._index_clips()
        return max(0.0, self._media_end)

    # ------------------------------------------------------------- 序列化
    def to_dict(self) -> dict:
        return {
            "app": "rbar",
            "version": 4,
            "audio_path": self.audio_path,
            "video_path": self.video_path,
            "clips": [c.to_dict() for c in self.clips],
            "chart": self.chart.to_dict(),
            "effects": [e.to_dict() for e in self.effects],
            "theme": self.theme.to_dict(),
            "render": self.render.to_dict(),
            "export": self.export.to_dict(),
        }

    def load_dict(self, d: dict) -> None:
        """就地更新（保持 chart 对象身份不变，撤销/重做后旧引用依然有效）。"""
        if not isinstance(d, dict) or d.get("app") not in (None, "rbar") or not isinstance(d.get("chart"), dict):
            raise ValueError("不是有效的节奏条工程")
        version = d.get("version", 1)
        if isinstance(version, bool) or not str(version).isdigit():
            raise ValueError("工程版本格式错误")
        old_version = int(version)
        if not 1 <= old_version <= 4:
            raise ValueError(f"不支持的工程版本：{old_version}")
        for field in ("theme", "render", "export"):
            if not isinstance(d.get(field, {}), dict):
                raise ValueError(f"工程字段格式错误：{field}")
        for obj, field in ((d, "clips"), (d, "effects"), (d["chart"], "notes")):
            values = obj.get(field, [])
            if not isinstance(values, list) or not all(isinstance(x, dict) for x in values):
                raise ValueError(f"工程字段格式错误：{field}")
        for field in ("audio_path", "video_path"):
            if not isinstance(d.get(field, ""), str):
                raise ValueError(f"工程路径格式错误：{field}")
        chart = Chart.from_dict(d["chart"])
        if any(not math.isfinite(n.t) or not math.isfinite(n.dur) or n.dur < 0 for n in chart.notes):
            raise ValueError("音符时间或长度无效")
        global_tm = chart.timemap
        self.chart.timemap = chart.timemap
        self.chart.notes = chart.notes
        self.chart.reindex()
        self.theme = Theme.from_dict(d.get("theme", {}))
        self.render = RenderSettings.from_dict(d.get("render", {}))
        self.export = ExportSettings.from_dict(d.get("export", {}))
        self.effects = [EffectCue.from_dict(x) for x in (d.get("effects") or [])
                        if isinstance(x, dict)]
        self.sort_effects()
        self.audio_path = str(d.get("audio_path", ""))
        self.video_path = str(d.get("video_path", ""))
        raw_clips = d.get("clips") or []
        self.clips = [MediaClip.from_dict(x) for x in raw_clips]
        if len({c.id for c in self.clips}) != len(self.clips):
            raise ValueError("工程片段标识重复")
        for clip in self.clips:
            if (clip.kind not in ("audio", "video") or clip.duration_ms < 0 or clip.src_start_ms < 0
                    or not all(map(math.isfinite, (clip.offset_ms, clip.src_start_ms, clip.duration_ms)))):
                raise ValueError("工程片段类型或时间无效")
        if not self.clips:
            # v1 工程只有 audio_path / video_path
            if self.audio_path:
                self.clips.append(MediaClip(path=self.audio_path, kind="audio",
                                            name=os.path.basename(self.audio_path),
                                            has_audio=True))
            if self.video_path:
                self.clips.append(MediaClip(path=self.video_path, kind="video",
                                            name=os.path.basename(self.video_path),
                                            has_audio=False))

        # 旧版视频+音频混在一起：拆成视频轨与音频轨，并建立链接
        for c in list(self.clips):
            if old_version < 3 and c.kind == "video" and c.has_audio:
                c.has_audio = False
                link = c.link_id or uuid.uuid4().hex[:10]
                c.link_id = link
                ac = MediaClip(path=c.path, kind="audio", offset_ms=c.offset_ms,
                               src_start_ms=c.src_start_ms, duration_ms=c.duration_ms,
                               name=c.name, has_audio=True, link_id=link)
                self.clips.append(ac)

        # 旧工程没有片段级 BPM：把全局 BPM 按源文件时间复制给每个音频片段
        if old_version < 3:
            for c in self.clips:
                if c.kind != "audio":
                    continue
                off = c.src_start_ms + (global_tm.offset_ms - c.offset_ms)
                segs = [BpmSegment(c.src_start_ms + (s.time_ms - c.offset_ms), s.bpm)
                        for s in global_tm.segments]
                c.timemap = TimeMap(segs, off)

        # 仅旧工程补最近片段。当前格式允许保留超出新媒体范围的未绑定音符。
        self.invalidate_clips()
        for n in self.chart.notes:
            if not self.clip_by_id(n.clip_id):
                c = self.nearest_note_clip(n.t) if old_version < 3 else self.audio_clip_at(n.t)
                n.clip_id = c.id if c else ""

        # 兼容字段
        acs = self.audio_clips
        vcs = self.video_clips
        if acs and not self.audio_path:
            self.audio_path = acs[0].path
        if vcs and not self.video_path:
            self.video_path = vcs[0].path

    @staticmethod
    def _rel(path: str, base: str) -> str:
        if not path:
            return ""
        try:
            return os.path.relpath(path, base)
        except ValueError:
            return path

    def _to_save_dict(self, path: str) -> dict:
        """把工程序列化为可直接 json.dump 的 dict（不写文件）。
        在主线程调用保证数据一致性；json.dumps + 写盘可在后台线程执行。
        """
        d = self.to_dict()
        base = os.path.dirname(os.path.abspath(path))
        d["audio_path"] = self._rel(self.audio_path, base)
        d["video_path"] = self._rel(self.video_path, base)
        for cd, raw in zip(d["clips"], self.clips):
            cd["path"] = self._rel(raw.path, base)
        if "export" in d and isinstance(d["export"], dict):
            d["export"].pop("output", None)
        return d

    def _to_json_str(self, path: str) -> str:
        """把工程序列化为 JSON 字符串（不写文件）；供后台线程写盘用。"""
        return json.dumps(self._to_save_dict(path), ensure_ascii=False, indent=2)

    def save(self, path: str, *, update_path: bool = True) -> None:
        path = os.path.abspath(path)
        if not path.lower().endswith(PROJECT_EXT):
            path += PROJECT_EXT
        write_json(path, self._to_save_dict(path))
        if update_path:
            self.path = path

    @staticmethod
    def load(path: str) -> "Project":
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        p = Project()
        p.load_dict(d)
        base = os.path.dirname(os.path.abspath(path))
        for key in ("audio_path", "video_path"):
            v = d.get(key, "")
            if v and not os.path.isabs(v):
                v = os.path.normpath(os.path.join(base, v))
            setattr(p, key, v)
        for c in p.clips:
            if c.path and not os.path.isabs(c.path):
                c.path = os.path.normpath(os.path.join(base, c.path))
        p.path = os.path.abspath(path)
        return p


# ------------------------------------------------------------------- 撤销栈
class UndoStack:
    """局部快照 + 音符增量。每次提交分配独立版本号，截断和分叉不复用保存点。"""

    def __init__(self, limit: int = 150):
        self.limit = limit
        self.revision = self._serial = 0
        self._undo: list[tuple[str, dict, dict]] = []
        self._redo: list[tuple[str, dict, dict]] = []

    def clear(self) -> None:
        self._serial += 1
        self.revision = self._serial
        self._undo.clear()
        self._redo.clear()

    def push(self, label: str, before: dict, after: dict) -> None:
        if before == after:
            return
        self._serial += 1
        self._undo.append((label, dict(before, _rev=self.revision), dict(after, _rev=self._serial)))
        self.revision = self._serial
        if len(self._undo) > self.limit:
            self._undo.pop(0)
        self._redo.clear()

    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo_label(self) -> str:
        return self._undo[-1][0] if self._undo else ""

    def redo_label(self) -> str:
        return self._redo[-1][0] if self._redo else ""

    def undo(self) -> tuple[str, dict] | None:
        if not self._undo:
            return None
        item = self._undo.pop()
        self._redo.append(item)
        self.revision = item[1]["_rev"]
        return (item[0], item[1])

    def redo(self) -> tuple[str, dict] | None:
        if not self._redo:
            return None
        item = self._redo.pop()
        self._undo.append(item)
        self.revision = item[2]["_rev"]
        return (item[0], item[2])

    # ------------------------------------------------------------ 历史面板
    def history(self) -> list[tuple[str, bool]]:
        """[(标签, 是否为当前状态), ...]：初始状态 → 各步操作 → 已撤销的重做分支。"""
        cur = len(self._undo)
        out: list[tuple[str, bool]] = [("初始状态", cur == 0)]
        for i, (label, _b, _a) in enumerate(self._undo):
            out.append((label or "修改", i + 1 == cur))
        for label, _b, _a in reversed(self._redo):
            out.append((label or "修改", False))
        return out

    def current_index(self) -> int:
        return len(self._undo)

    def jump(self, index: int) -> tuple[str, dict] | None:
        """跳到历史中的某个状态；返回最终要恢复的快照。"""
        cur = len(self._undo)
        if index < 0 or index > cur + len(self._redo) or index == cur:
            return None
        # 各域取最后经过的状态；增量音符操作不能互相覆盖，必须按顺序重放。
        move = self.undo if index < cur else self.redo
        merged = {}
        patches = []
        for _ in range(abs(index - cur)):
            label, state = move()
            if "notes" in state:
                patches.clear()
            patches.extend(state.get("patches", ()))
            merged.update(state)
        if patches:
            merged["patches"] = patches
        else:
            merged.pop("patches", None)
        return label, merged
