"""片段节拍命令。编辑使用源内毫秒，界面在边界处换算时间轴坐标。"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from ..model import MediaClip, Project
from ..timing import BpmSegment, TimeMap

if TYPE_CHECKING:
    from ..doc import Doc


def timeline_map(clip: MediaClip) -> TimeMap:
    return TimeMap([BpmSegment(clip.source_to_timeline(s.time_ms), s.bpm)
                    for s in clip.timemap.segments],
                   clip.source_to_timeline(clip.timemap.offset_ms))


def beats(project: Project, duration_ms: float) -> list[float]:
    """拼接各段的节拍供节拍器使用，媒体之间的空档没有节拍。"""
    def grid(tm: TimeMap, start: float, end: float) -> list[float]:
        try:
            return tm.grid_lines(start, end, 1.0, limit=None)
        except (ValueError, ArithmeticError):
            logging.exception("无效的节拍范围：%s 至 %s", start, end)
            return []

    if not project.audio_clips:
        return grid(project.chart.timemap, 0.0, duration_ms or 60000.0)
    times = []
    for clip in project.audio_clips:
        positions = grid(clip.timemap, clip.src_start_ms, clip.source_end_ms())
        times.extend(clip.source_to_timeline(t) for t in positions)
    return sorted(times)


def _commit(doc: Doc, clip: MediaClip, segments: list[BpmSegment], label: str,
            offset: float | None = None) -> None:
    doc.edit(label, lambda: clip.timemap.set_segments(segments, offset), include_clips=True)


def insert(doc: Doc, clip: MediaClip, source_ms: float, bpm: float, label="添加 BPM 段") -> None:
    segments = [s for s in clip.timemap.segments if abs(s.time_ms - source_ms) > 1e-6]
    segments.append(BpmSegment(source_ms, bpm))
    _commit(doc, clip, segments, label)


def update(doc: Doc, clip: MediaClip, index: int, source_ms: float, bpm: float,
           label="修改 BPM 段") -> None:
    segments = list(clip.timemap.segments)
    if 0 <= index < len(segments):
        segments[index] = BpmSegment(source_ms if index else segments[0].time_ms, bpm)
        _commit(doc, clip, segments, label)


def remove(doc: Doc, clip: MediaClip, index: int) -> None:
    segments = list(clip.timemap.segments)
    if 0 < index < len(segments):
        segments.pop(index)
        _commit(doc, clip, segments, "删除 BPM 段")


def unify(doc: Doc, clip: MediaClip, bpm: float, offset: float, label="统一 BPM") -> None:
    _commit(doc, clip, [BpmSegment(offset, bpm)], label, offset)
