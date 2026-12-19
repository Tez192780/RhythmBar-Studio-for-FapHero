"""时间轴的 Qt 信号、实例状态、外部接口与绘制入口。"""

from __future__ import annotations

import sys
import numpy as np
from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget
from ...doc import Doc
from ...model import Note
from ...rendering.colors import parse_paint
from .constants import (
    GUTTER, BPM_H, RULER_H, ROW_H, WAVE_MIN, VIDEO_H, AUDIO_WAVE_H, AUDIO_SPEC_H, BG,
)
from .layout import TimelineLayout
from .background import BackgroundCache
from .tracks import TrackPainting
from .overlay import OverlayPainting
from .interaction import TimelineInteraction
from .menu import TimelineMenu


class TimelineWidget(
    TimelineLayout, BackgroundCache, TrackPainting, OverlayPainting,
    TimelineInteraction, TimelineMenu, QWidget,
):
    """谱面编辑时间轴。

    性能要点：静态层（行底色 / 波形 / 网格 / 标尺 / BPM 条 / 左侧标题）
    渲染到一块比控件更宽的 QPixmap 上，播放滚动时直接平移复用，
    只有滚动超过余量才重画一次 —— 否则每帧全量重绘会拖垮主线程，
    连带音频拉取被饿死（界面上表现为持续卡顿）。
    """

    BG_MARGIN = 320          # 背景缓存向右侧多画这么多像素

    seekRequested = Signal(float)
    statusMessage = Signal(str)
    rowChanged = Signal(int)
    bpmEditRequested = Signal(int)        # BPM 段序号
    bpmAddRequested = Signal(float)       # 在此时间加 BPM 段
    notesChanged = Signal()               # 谱面结构变化（需要刷新预览）
    copyRequested = Signal()
    pasteRequested = Signal(float, int)   # 粘贴到这里：(时间ms, 行号；-1=保持原来的行)
    duplicateRequested = Signal()         # 向后复制一份
    selectAllRequested = Signal()
    fillRequested = Signal(float, float)  # 区间填充：(t0, t1)；t1<=t0 表示“从 t0 开始”
    loopChanged = Signal()                # 循环区间被改（同步 UI 勾选状态）
    clipSelected = Signal(str)
    clipMoveStarted = Signal()
    clipMoved = Signal()                  # 拖动结束，需要重建混音
    clipSplitRequested = Signal()
    clipDeleteRequested = Signal()
    effectDragStarted = Signal()
    effectPreviewChanged = Signal()
    effectSelected = Signal(int)          # 选中特效点的序号（-1 = 无）
    effectCreateRequested = Signal(float)  # 在此时刻新建特效点

    def __init__(self, doc: Doc, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.shortcuts = {}
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumHeight(BPM_H + RULER_H + ROW_H + WAVE_MIN)
        self.setContextMenuPolicy(Qt.DefaultContextMenu)

        self._peaks: np.ndarray | None = None
        self._dur_ms = 0.0
        self._pos_ms = 0.0
        self._playing = False
        self._clips: list = []
        self._video_items: list = []
        self._audio_items: list = []
        self._specs: dict = {}
        self._spec = None
        self._spec_clip_id = ""
        self._effect_drag = None
        self._fx_key = None
        self._fx_offset = 0
        self._fx_rows = []
        self._clip_drag = None
        self._clip_hover = None
        self._snap_guide = None
        self._xr: tuple[float, float] | None = None      # 增量补画时的像素范围
        self._hover: Note | None = None
        self._hover_bpm = -1
        self._mode = ""
        self._press_pos = QPoint()
        self._press_ms = 0.0
        self._anchor: Note | None = None
        self._bpm_index = -1
        self._paint_row = 0
        self._paint_key = ""
        self._paint_last = 0.0
        self._paint_anchor = 0.0
        self._paint_count = 0
        self._range_anchor = 0.0
        self._mouse_ms = None            # 鼠标在时间轴上的时间/行（粘贴用）
        self._mouse_row = -1
        self._clipboard_has = False
        self._clipboard_effects = False
        self._drag_orig: dict[int, tuple[float, int, float]] = {}
        self._rubber: QRect | None = None
        if sys.platform == "darwin":
            # Mac 上没有 Consolas / 微软雅黑，Qt 会回退并报 font alias 警告
            self._ruler_font = QFont("Menlo", 8)
            self._small = QFont("PingFang SC", 8)
        else:
            self._ruler_font = QFont("Consolas", 8)
            self._small = QFont("Microsoft YaHei UI", 8)
        self._fps_times: list[float] = []
        # 背景缓存
        self._bg: QPixmap | None = None
        self._bg_alt: QPixmap | None = None
        self._bg_t0 = 0.0
        self._bg_meta: tuple | None = None
        self._rev = 0            # 内容版本号，变了就丢弃缓存
        # 音符画笔缓存（逐音符 new QPen/QColor 是最大的性能杀手）
        self._pens: dict[str, tuple] = {}
        self._pens_sig: tuple | None = None
        self._handle_pen = QPen(QColor("#8ab4f8"), 1.6)
        self._handle_brush = QBrush(QColor("#8ab4f8"))

    # ------------------------------------------------------------ 外部接口
    def set_audio(self, peaks: np.ndarray | None, duration_ms: float) -> None:
        self._peaks = peaks
        self._dur_ms = float(duration_ms)
        self._bg = None
        self.update()

    def set_duration(self, duration_ms: float) -> None:
        self._dur_ms = float(duration_ms)
        self._bg = None
        self.update()

    def set_clips(self, items) -> None:
        """媒体片段条：items = [(MediaClip, Filmstrip|peaks|None), ...]。"""
        self._clips = list(items or [])
        self._video_items = [(c, x) for c, x in self._clips if c.kind == "video"]
        self._audio_items = [(c, x) for c, x in self._clips if c.kind == "audio"]
        self._bg = None
        self._update_min_height()
        self.update()

    def set_filmstrip(self, film) -> None:
        """兼容旧调用（单个片段）。"""
        self.set_clips([] if film is None else [(film, film)])

    def set_spectrograms(self, specs: dict) -> None:
        self._specs = dict(specs or {})
        self._spec = next(iter(self._specs.values()), None)
        self._bg = None
        self._update_min_height()
        self.update()

    def clear_spectrograms(self) -> None:
        self.set_spectrograms({})

    def set_spectrogram(self, spec) -> None:
        """兼容旧调用：只有一段时也能用。"""
        if spec is None:
            self.clear_spectrograms()
        else:
            cid = self._audio_items[0][0].id if self._audio_items else ""
            self.set_spectrograms({cid: spec})

    def _update_min_height(self) -> None:
        extra = (VIDEO_H if self._video_items and self.doc.state.show_video else 0)
        if self._audio_items:
            extra += AUDIO_WAVE_H
        if self._specs:
            extra += AUDIO_SPEC_H
        self.setMinimumHeight(BPM_H + RULER_H + ROW_H + extra)

    def set_position(self, ms: float, playing: bool = False) -> None:
        st = self.doc.state
        prev_x = self._pos_ms
        self._pos_ms = float(ms)
        self._playing = playing
        if playing and st.follow:
            anchor = (0.45 * max(1.0, self.width() - GUTTER)) / max(1e-6, st.px_per_ms)
            st.view_t0 = self._pos_ms - anchor
            self.update()
            return
        if any(parse_paint(style.color).seconds for style in self.doc.project.theme.styles.values()):
            self.update()
            return
        # 只刷新当前时间附近，省性能
        for t in (prev_x, self._pos_ms):
            x = self.ms_to_x(t)
            if -20 <= x <= self.width() + 20:
                self.update(QRect(int(x) - 3, 0, 8, self.height()))

    def set_selection_visible(self) -> None:
        self.update()

    # ------------------------------------------------------------ 绘制
    def paintEvent(self, ev) -> None:  # noqa: N802
        import time as _t

        t_start = _t.perf_counter()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, False)
        w, h = self.width(), self.height()
        st = self.doc.state
        p.fillRect(0, 0, w, h, BG)
        # 静态层：直接平移复用缓存
        self._ensure_bg(w, h)
        if self._bg is not None:
            dx = int(round((self._bg_t0 - st.view_t0) * st.px_per_ms))
            p.drawPixmap(dx, 0, self._bg)
        # 动态层
        self._draw_effect_cues(p, w)
        self._draw_notes(p, w)
        self._draw_clip_snap_guide(p, h)
        self._draw_range(p, w, h)
        self._draw_rubber(p)
        self._draw_loop(p, w, h)
        self._draw_playhead(p, h)
        p.end()

        dt = _t.perf_counter() - t_start
        self._fps_times.append(dt)
        del self._fps_times[:-30]

    def fps(self) -> float:
        if not self._fps_times:
            return 0.0
        avg = sum(self._fps_times) / len(self._fps_times)
        return 1.0 / avg if avg > 0 else 0.0
