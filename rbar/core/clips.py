"""媒体片段与其绑定音符的联动；一次用户操作只提交一个撤销步骤。"""
from __future__ import annotations

import os
import uuid
from typing import TYPE_CHECKING

from ..model import MediaClip, Note, Project

if TYPE_CHECKING:
    from ..doc import Doc


class ClipMove:
    """以手势开始时的绝对位置计算，吸附与像素换算留给时间轴。"""

    def __init__(self, project: Project, clip: MediaClip):
        self.project = project
        self.clip = clip
        self.group = project.linked_clips(clip) or [clip]
        self.orig = {c.id: c.offset_ms for c in self.group}
        ids = {c.id for c in self.group if c.kind == "audio"}
        self.notes = [(n, n.t) for n in project.chart.notes if n.clip_id in ids]
        self.last = 0.0

    def try_move(self, delta: float) -> bool:
        for clip in self.group:
            start = self.orig[clip.id] + delta
            if start < 0:
                return False
            for other in self.project.clips:
                if other.id in self.orig or other.kind != clip.kind:
                    continue
                if start < other.end_ms() - 1e-6 and start + clip.duration_ms > other.offset_ms + 1e-6:
                    return False
        if abs(delta - self.last) > 1e-9:
            for clip in self.group:
                clip.offset_ms = self.orig[clip.id] + delta
            for note, original in self.notes:
                note.t = max(0.0, original + delta)
            self.last = delta
            self.project.invalidate_clips()
            self.project.chart.sort()
        return True


def split(doc: Doc, c: MediaClip, cut: float) -> bool:
    if not c.contains_time(cut) or cut - c.offset_ms < 2.0 or c.end_ms() - cut < 2.0:
        return False
    group = doc.project.linked_clips(c)
    before = doc.snapshot(include_clips=True)
    right_link = uuid.uuid4().hex[:10]
    new_clips = []
    for old in group:
        if not old.contains_time(cut):
            continue
        left_dur = cut - old.offset_ms
        right_dur = old.end_ms() - cut
        if left_dur < 2 or right_dur < 2:
            continue
        right = old.clone()
        right.offset_ms = cut
        right.src_start_ms = old.timeline_to_source(cut)
        right.duration_ms = right_dur
        right.link_id = right_link if old.link_id else ""
        old.duration_ms = left_dur
        new_clips.append(right)
        if old.kind == "audio":
            for n in list(doc.project.chart.notes):
                if n.clip_id != old.id:
                    continue
                if n.t >= cut:
                    n.clip_id = right.id
                elif n.t + n.dur > cut > n.t:
                    # 长条跨切点：拆成两条
                    right_n = Note(cut, n.type, n.lane, n.end - cut, n.side, right.id)
                    n.dur = cut - n.t
                    doc.project.chart.notes.append(right_n)
    if not new_clips:
        return False
    doc.project.clips.extend(new_clips)
    doc.commit_external("切分片段", before)
    return True


def delete(doc: Doc, c: MediaClip) -> None:
    group = doc.project.linked_clips(c)
    ids = {x.id for x in group}
    before = doc.snapshot(include_clips=True)
    doc.project.clips = [x for x in doc.project.clips if x.id not in ids]
    doc.project.chart.notes = [
        n for n in doc.project.chart.notes if n.clip_id not in ids]
    doc.state.selected_clip_id = ""
    doc.clear_selection()
    doc.commit_external("删除片段", before)


def insert_media(doc: Doc, path: str, mode: str, position: float, *,
                 audio_ms: float | None, video_ms: float | None) -> tuple[list[MediaClip], float, int]:
    project = doc.project
    if mode not in ("insert", "append", "replace") or (audio_ms is None and video_ms is None):
        raise ValueError("缺少媒体或无效的导入模式")
    if mode == "insert" and any(c.offset_ms < position < c.end_ms() for c in project.clips):
        raise ValueError("插入点位于片段内部，请先切分片段或选择片段边界。")
    before = doc.snapshot(include_clips=True)
    is_video = video_ms is not None
    group_dur = max(audio_ms or 0, video_ms or 0, 1000.0)
    clips = doc.project.clips
    if mode == "replace":
        clips.clear()
        start = 0.0
    elif mode == "insert":
        start = position
        moved = {c.id for c in clips if c.offset_ms >= start}
        for c in clips:
            if c.id in moved:
                c.offset_ms += group_dur
        for note in project.chart.notes:
            if note.clip_id in moved:
                note.t += group_dur
    else:                                   # append
        start = doc.project.media_end_ms()

    link = uuid.uuid4().hex[:10] if is_video and audio_ms is not None else ""
    made: list[MediaClip] = []
    if is_video:
        made.append(MediaClip(path=path, kind="video", offset_ms=start,
                              duration_ms=max(video_ms, 1000.0),
                              name=os.path.basename(path), has_audio=False,
                              link_id=link))
    if audio_ms is not None:
        made.append(MediaClip(path=path, kind="audio", offset_ms=start,
                              duration_ms=max(audio_ms, 1000.0),
                              name=(os.path.basename(path) + "（音频）") if is_video
                              else os.path.basename(path),
                              has_audio=True, link_id=link))
    clips.extend(made)

    unbound = 0
    if mode == "replace":
        for note in project.chart.notes:
            owner = project.audio_clip_at(note.t)
            note.clip_id = owner.id if owner else ""
            if owner is None:
                unbound += 1
    doc.commit_external("导入媒体", before)
    return made, group_dur, unbound
