"""视口、轨道布局、坐标换算与命中测试。"""

from __future__ import annotations

from heapq import heappop, heappush

from PySide6.QtCore import QPoint, QPointF, QRectF
from ...core import notes
from ...model import Note
from .constants import (
    GUTTER, BPM_H, RULER_H, ROW_H, VIDEO_H, AUDIO_WAVE_H, AUDIO_SPEC_H, FX_H, NOTE_W,
)


class TimelineLayout:
    def zoom_to_fit(self) -> None:
        st = self.doc.state
        span = self._total_span()
        w = max(120.0, self.width() - GUTTER - 20.0)
        st.px_per_ms = max(0.0005, min(20.0, w / max(1.0, span)))
        st.view_t0 = -400.0
        self.update()

    def zoom_at(self, x: float, factor: float) -> None:
        st = self.doc.state
        anchor_ms = self.x_to_ms(x)
        st.px_per_ms = max(0.0005, min(40.0, st.px_per_ms * factor))
        st.view_t0 = anchor_ms - (x - GUTTER) / st.px_per_ms
        self.update()

    def scroll_by(self, dt_ms: float) -> None:
        self.doc.state.view_t0 += dt_ms
        self.update()

    def ensure_visible(self, ms: float) -> None:
        st = self.doc.state
        x = self.ms_to_x(ms)
        if x < GUTTER + 40:
            st.view_t0 = ms - 40.0 / st.px_per_ms
            self.update()
        elif x > self.width() - 40:
            st.view_t0 = ms - (self.width() - 40 - GUTTER) / st.px_per_ms
            self.update()

    def _total_span(self) -> float:
        lo, hi = self.doc.project.chart.bounds()
        if self._clips:
            lo = min([lo] + [c.offset_ms for c, _ in self._clips])
        lo = min(0.0, lo)
        hi = max(hi + 1500.0, self._dur_ms, self.doc.project.media_end_ms())
        hi = max(hi, max((c.t + c.dur_ms for c in self.doc.project.effects), default=0.0))
        return max(4000.0, hi - lo + 500.0)

    # ------------------------------------------------------------ 坐标换算
    def ms_to_x(self, ms: float) -> float:
        return GUTTER + (float(ms) - self.doc.state.view_t0) * self.doc.state.px_per_ms

    def x_to_ms(self, x: float) -> float:
        return self.doc.state.view_t0 + (float(x) - GUTTER) / max(1e-6, self.doc.state.px_per_ms)

    def rows(self) -> list[str]:
        return self.doc.project.theme.active_rows()

    def _row_h(self) -> float:
        n = max(1, len(self.rows()))
        extra = self._fx_h()
        extra += VIDEO_H if self._video_items and self.doc.state.show_video else 0
        if self._audio_items:
            extra += AUDIO_WAVE_H
        if self._spec_on():
            extra += AUDIO_SPEC_H
        avail = self.height() - BPM_H - RULER_H - extra
        return max(ROW_H, min(54.0, avail / n * 0.45))

    def _rows_top(self) -> float:
        return BPM_H + RULER_H

    def _rows_bottom(self) -> float:
        return self._rows_top() + len(self.rows()) * self._row_h()

    def _fx_top(self) -> float:
        return self._rows_bottom()

    def _fx_lanes(self):
        """Assign overlapping effects separate rows. Paint and hit-testing use the same layout."""
        project = self.doc.project
        key = (project, id(project.effects), len(project.effects), project.effect_revision,
               self.doc.state.px_per_ms, self._fx_capacity())
        if self._fx_key != key:
            lanes, free, busy = [[]], [0], []
            padding = 12 / self.doc.state.px_per_ms
            for i, cue in sorted(enumerate(project.effects), key=lambda pair: pair[1].t):
                while busy and busy[0][0] <= cue.t:
                    _, lane = heappop(busy)
                    heappush(free, lane)
                for j, spec in enumerate(cue.specs):
                    if not free:
                        heappush(free, len(lanes))
                        lanes.append([])
                    lane = heappop(free)
                    lanes[lane].append((i, j))
                    heappush(busy, (cue.t + spec.dur_ms + padding, lane))
            self._fx_key = key
            self._fx_rows = lanes
            self._fx_offset = min(self._fx_offset, max(0, len(lanes) - self._fx_capacity()))
        return self._fx_rows

    def _fx_capacity(self) -> int:
        media = self._video_h() + self._audio_h() + self._spec_h()
        available = self.height() - BPM_H - RULER_H - ROW_H * len(self.rows()) - media
        return max(1, min(6, int(available // FX_H)))

    def _fx_h(self) -> float:
        return FX_H * min(self._fx_capacity(), len(self._fx_lanes()))

    def reveal_effect(self) -> None:
        state = self.doc.state
        target = (state.selected_effect, state.selected_spec)
        for lane, items in enumerate(self._fx_lanes()):
            if target in items:
                self._fx_offset = max(lane + 1 - self._fx_capacity(), min(lane, self._fx_offset))
                break
        self.update()

    def is_fx_row(self, y: float) -> bool:
        return self._fx_top() <= y < self._fx_top() + self._fx_h()

    def _video_h(self) -> float:
        return VIDEO_H if self._video_items and self.doc.state.show_video else 0.0

    def _video_top(self) -> float:
        return self._fx_top() + self._fx_h()

    def _audio_top(self) -> float:
        return self._video_top() + self._video_h()

    def _audio_h(self) -> float:
        return AUDIO_WAVE_H if self._audio_items else 0.0

    def _film_h(self) -> float:
        return self._video_h() + self._audio_h()

    def _film_top(self) -> float:
        return self._rows_bottom()

    def _spec_on(self) -> bool:
        return bool(self._specs) and bool(self._audio_items) and self.doc.state.show_spectrum

    def _spec_top(self) -> float:
        return self._audio_top() + self._audio_h()

    def _spec_h(self) -> float:
        return AUDIO_SPEC_H if self._spec_on() else 0.0

    def _wave_top(self) -> float:
        return self._audio_top()

    def _wave_h(self) -> float:
        return self._audio_h()

    def _media_bottom(self) -> float:
        return self._spec_top() + self._spec_h()

    def row_y(self, i: int) -> float:
        return self._rows_top() + i * self._row_h()

    def row_at(self, y: float) -> int:
        n = len(self.rows())
        i = int((y - self._rows_top()) // self._row_h())
        return max(0, min(n - 1, i))

    def snap(self, ms: float) -> float:
        st = self.doc.state
        if not st.snap_on or st.snap_divisor <= 0:
            return float(ms)
        return notes.snap(self.doc.project, ms, st.snap_divisor)

    # -- 媒体片段：视频轨 + 音频轨
    def _clip_rect(self, clip):
        dur = clip.duration_ms or 1000.0
        x0 = self.ms_to_x(clip.offset_ms)
        x1 = self.ms_to_x(clip.offset_ms + dur)
        if clip.kind == "video":
            y0, hh = self._video_top(), self._video_h()
        else:
            y0, hh = self._audio_top(), self._audio_h()
        return QRectF(x0, y0 + 1.0, max(2.0, x1 - x0), max(2.0, hh - 2.0))

    def _clip_at_pos(self, pos: QPoint):
        y = pos.y()
        if self._video_h() > 0 and self._video_top() <= y < self._video_top() + self._video_h():
            for c, fs in self._video_items:
                if self._clip_rect(c).adjusted(-2, 0, 2, 0).contains(QPointF(pos)):
                    return c
        if self._audio_h() > 0 and self._audio_top() <= y < self._audio_top() + self._audio_h():
            for c, pk in self._audio_items:
                if self._clip_rect(c).adjusted(-2, 0, 2, 0).contains(QPointF(pos)):
                    return c
        return None

    # -- 音符
    def _note_owner(self, n: Note):
        c = self.doc.project.clip_by_id(n.clip_id) if n.clip_id else None
        if c is None:
            c = self.doc.project.audio_clip_at(n.t)
        if c is None or c.kind != "audio":
            return None
        return c

    def _note_visible(self, n: Note) -> bool:
        if not n.clip_id or not self.doc.project.audio_clips:
            return True  # 替换为较短媒体时，未绑定的原音符仍然可见、可编辑。
        c = self._note_owner(n)
        return c is not None and c.contains_time(n.t, 0.8)

    def _note_x_range(self, n: Note) -> tuple[float, float]:
        x = self.ms_to_x(n.t)
        x2 = self.ms_to_x(n.end)
        return (min(x, x2), max(x, x2))

    # ------------------------------------------------------------ 命中测试
    def _note_at(self, pos: QPoint) -> Note | None:
        if pos.x() < GUTTER or pos.y() < self._rows_top() or pos.y() >= self._rows_bottom():
            return None
        row = self.row_at(pos.y())
        rows = self.rows()
        if not rows:
            return None
        key = rows[row]
        ms = self.x_to_ms(pos.x())
        tol = max(60.0, 10.0 / max(1e-6, self.doc.state.px_per_ms))
        best = None
        for n in self.doc.project.chart.in_range(ms - tol - 2000.0, ms + tol):
            if not self._note_visible(n):
                continue
            if n.type != key and n.lane != row:
                continue
            x, x2 = self._note_x_range(n)
            if n.dur > 0 and x - 4 <= pos.x() <= x2 + 10:
                return n
            if abs(x - pos.x()) <= NOTE_W / 2 + 6:
                return n
            if best is None and abs(self.ms_to_x(n.t) - pos.x()) <= 4:
                best = n
        return best

    def _tail_at(self, pos: QPoint) -> Note | None:
        """命中「长条尾端」把手。

        已有长条：抓尾端附近（±5px）。
        单点音符：抓它右侧外侧那一小条（4~10px），音符本体始终是「拖动移动」。
        """
        n = self._note_at(pos)
        if n is None:
            return None
        x2 = self.ms_to_x(n.end)
        if n.dur > 0:
            return n if abs(pos.x() - x2) <= 5 else None
        dx = pos.x() - x2
        return n if 4.0 <= dx <= 10.0 else None

    def _fx_target(self, pos: QPoint) -> tuple[int, int, str]:
        """The lower grip stays accessible even if a short effect is only a pixel wide."""
        if pos.x() < GUTTER or not self.is_fx_row(pos.y()):
            return -1, -1, ""
        row, y = divmod(pos.y() - self._fx_top(), FX_H)
        items = self._fx_lanes()[self._fx_offset + int(row)]
        for i, j in items:
            cue = self.doc.project.effects[i]
            left = self.ms_to_x(cue.t)
            right = self.ms_to_x(cue.t + cue.specs[j].dur_ms)
            head, tail = abs(pos.x() - left), abs(pos.x() - right)
            if tail <= 6 and (y >= FX_H - 10 or tail < head):
                return i, j, "tail"
            if head <= 7:
                return i, j, "head"
            if left < pos.x() < right:
                return i, j, "body"
        return -1, -1, ""

    def _effects_in_rect(self, rect):
        lanes = self._fx_lanes()[self._fx_offset:self._fx_offset + self._fx_capacity()]
        top = self._fx_top()
        for row, items in enumerate(lanes):
            y = top + row * FX_H
            if rect.bottom() < y + 2 or rect.top() > y + FX_H - 2:
                continue
            for i, j in items:
                cue = self.doc.project.effects[i]
                left = self.ms_to_x(cue.t)
                right = self.ms_to_x(cue.t + cue.specs[j].dur_ms)
                if left - 5 <= rect.right() and right + 2 >= max(GUTTER, rect.left()):
                    yield i, j

    def _fx_hit(self, pos: QPoint) -> tuple[int, bool]:
        index, _, part = self._fx_target(pos)
        return index, part == "tail"

    def _bpm_at(self, pos: QPoint) -> int:
        if pos.y() > BPM_H:
            return -1
        ms = self.x_to_ms(pos.x())
        clip = self.doc.project.clip_by_id(self.doc.state.selected_clip_id)
        if clip is None or clip.kind != "audio":
            clip = self.doc.project.audio_clip_at(ms)
        if clip is None:
            return -1
        segs = clip.timemap.segments
        for i, s in enumerate(segs):
            if i == 0:
                continue
            if abs(self.ms_to_x(clip.source_to_timeline(s.time_ms)) - pos.x()) <= 5:
                return i
        for i in range(len(segs) - 1, -1, -1):
            if ms >= clip.source_to_timeline(segs[i].time_ms):
                return i
        return 0
