"""音符命令共用同一套片段归属、时间换算与撤销入口。"""
from __future__ import annotations

import math
from typing import TYPE_CHECKING, Callable

from ..model import MediaClip, Note, Project

if TYPE_CHECKING:
    from ..doc import Doc


def snap(project: Project, ms: float, divisor: float, clip: MediaClip | None = None) -> float:
    clip = clip or project.audio_clip_at(ms)
    if clip is None:
        return ms if project.audio_clips else project.chart.timemap.snap(ms, divisor)
    src = clip.timeline_to_source(ms)
    return clip.source_to_timeline(clip.timemap.snap(src, divisor))


def _bind(project: Project, note: Note) -> bool:
    owner = project.audio_clip_at(note.t)
    if owner is None and project.audio_clips:
        return False
    note.clip_id = owner.id if owner else ""
    return True


def paste(doc: Doc, clipboard: list[dict], anchor: float, at_ms: float, at_row: int | None) -> int:
    if not clipboard:
        return 0
    rows = doc.project.theme.active_rows()
    notes = [Note.from_dict(data) for data in clipboard]
    lanes = [rows.index(n.type) if n.type in rows else n.lane for n in notes]
    shift = int(at_row) - min(lanes) if at_row is not None else 0
    added = []
    for note, lane in zip(notes, lanes):
        note.t = max(0.0, float(at_ms) + (note.t - anchor))
        if not _bind(doc.project, note):
            continue
        if at_row is not None and rows:
            note.lane = max(0, min(len(rows) - 1, lane + shift))
            note.type = rows[note.lane]
        added.append(note)
    if added:
        doc.add_notes("粘贴", added)
        doc.set_selection(added)
    return len(added)


def duplicate_forward(doc: Doc) -> None:
    sel = sorted(doc.selection, key=lambda n: n.t)
    if not sel:
        return
    clip = doc.project.clip_by_id(sel[0].clip_id) or doc.project.audio_clip_at(sel[0].t)
    if clip is None and doc.project.audio_clips:
        return
    if clip is not None:
        tm = clip.timemap
        b0 = tm.beat(clip.timeline_to_source(sel[0].t))
        b1 = tm.beat(clip.timeline_to_source(max(n.end for n in sel)))
    else:
        tm = doc.project.chart.timemap
        b0, b1 = tm.beat(sel[0].t), tm.beat(max(n.end for n in sel))
    bar = 4.0
    span = max(1.0, b1 - b0)                 # 至少一个整拍
    if span > bar:
        # 向上取整到整小节：向下取整会让长选区复制后和原选区重叠
        span = math.ceil(span / bar - 1e-9) * bar
    if clip is not None:
        delta = (clip.source_to_timeline(tm.ms(b0 + span))
                 - clip.source_to_timeline(tm.ms(b0)))
    else:
        delta = tm.ms(b0 + span) - tm.ms(b0)
    added = []
    for n in sel:
        clone = Note(*n.values())
        clone.t += delta
        if _bind(doc.project, clone):
            added.append(clone)
    if added:
        doc.add_notes("向后复制", added)
        doc.set_selection(added)


def quantize(doc: Doc, snap_time: Callable[[float], float] | None = None) -> None:
    if not doc.selection:
        return

    def apply():
        for n in doc.selection:
            if snap_time is not None:
                n.t = snap_time(n.t)
            else:
                clip = doc.project.clip_by_id(n.clip_id)
                n.t = snap(doc.project, n.t, doc.state.snap_divisor, clip)

    doc.change_notes("量化", apply)


def mirror(doc: Doc) -> None:
    sel = sorted(doc.selection, key=lambda n: n.t)
    if len(sel) < 2:
        return
    t0, t1 = sel[0].t, max(n.end for n in sel)

    def fn():
        for n in doc.selection:
            n.t = t0 + (t1 - n.end)
            if doc.project.audio_clips:
                owner = doc.project.audio_clip_at(n.t)
                if owner is not None:
                    n.clip_id = owner.id

    doc.change_notes("镜像", fn)


def nudge(doc: Doc, delta_ms: float) -> None:
    if not doc.selection:
        return

    def apply():
        for n in doc.selection:
            n.t = max(0.0, n.t + delta_ms)

    doc.change_notes("微调位置", apply)


def nudge_row(doc: Doc, d: int) -> None:
    rows = doc.project.theme.active_rows()
    if not rows or not doc.selection:
        return

    def apply():
        for n in doc.selection:
            n.lane = max(0, min(len(rows) - 1, n.lane + d))
            n.type = rows[n.lane]

    doc.change_notes("换行", apply)


def fill(doc: Doc, times, keys, clip: MediaClip | None) -> int:
    chart = doc.project.chart
    lane_of = {k: i for i, k in enumerate(doc.project.theme.active_rows())}
    new_notes: list[Note] = []
    seen: set[tuple[float, int]] = set()
    for i, t in enumerate(times):
        owner = doc.project.audio_clip_at(t)
        if clip is not None:
            if not clip.contains_time(t):
                continue
            owner = clip
        elif doc.project.audio_clips and owner is None:
            continue
        k = keys[i % len(keys)]
        lane = lane_of.get(k, 0)
        key = (round(float(t), 3), lane)
        if key in seen:
            continue
        seen.add(key)
        if chart.find_at(t, lane, 0.5) is not None:
            continue
        new_notes.append(Note(t, k, lane, clip_id=owner.id if owner else ""))
    doc.add_notes("区间填充", new_notes)
    return len(new_notes)


def set_type(doc: Doc, key: str) -> None:
    rows = doc.project.theme.active_rows()
    lane = rows.index(key) if key in rows else 0

    def fn():
        for n in doc.selection:
            n.type = key
            n.lane = lane

    doc.change_notes("修改类型", fn)


def extend_hold(doc: Doc, bars: float, position_ms: float) -> None:
    sel = list(doc.selection)
    if not sel:
        return
    n0 = sel[0]
    clip = doc.project.clip_by_id(n0.clip_id) or doc.project.audio_clip_at(n0.t)
    bpm = 120.0
    if clip is not None:
        src = clip.timeline_to_source(position_ms)
        bpm = clip.timemap.bpm_at(src)
    elif not doc.project.audio_clips:
        bpm = doc.project.chart.timemap.bpm_at(position_ms)
    delta = (60000.0 / bpm) * 4.0 * bars

    def fn():
        for n in doc.selection:
            n.dur = max(0.0, n.dur + delta)

    doc.change_notes("调整长条", fn)
