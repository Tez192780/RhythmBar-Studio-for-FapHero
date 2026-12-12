"""可重放的谱面增量与局部快照。工程对象仅在调用线程上变更。"""
from __future__ import annotations

import copy

from ..model import Chart, EffectCue, MediaClip, Note, Project, RenderSettings
from ..theme import Theme
from ..timing import TimeMap


class ChangeSet(frozenset):
    """变更域保留字符串协议，统一界面和评分器的失效条件。"""

    @property
    def notes_changed(self):
        return not self.isdisjoint(("notes", "patches"))

    @property
    def timing_changed(self):
        return not self.isdisjoint(("timemap", "clips", "timing"))

    @property
    def history_changed(self):
        return bool(self - {"visual", "export", "timing", "size"})


def snapshot(project: Project, include_theme=False, include_clips=False, include_render=False) -> dict:
    """复杂编辑的兜底快照；提交时剔除未变化的域。"""
    snap = {"notes": [n.values() for n in project.chart.notes],
            "timemap": project.chart.timemap.to_dict(),
            "effects": [e.to_dict() for e in project.effects]}
    if include_theme:
        snap["theme"] = copy.deepcopy(project.theme.to_dict())
    if include_clips:
        snap["clips"] = [c.to_dict() for c in project.clips]
    if include_render:
        snap["render"] = project.render.to_dict()
    return snap


def restore(project: Project, snap: dict) -> None:
    chart = project.chart
    if "timemap" in snap:
        chart.timemap = TimeMap.from_dict(snap["timemap"])
    if "notes" in snap:
        chart.notes = [Note(*row) for row in snap["notes"]]
    for remove, insert in snap.get("patches", ()):
        # Sorted positions disambiguate even identical simultaneous notes. Each
        # patch is relative to its predecessor, not to the final sorted list.
        if len(remove) + len(insert) < 32:
            for i in reversed(remove):
                chart.notes.pop(i)
            for i, row in insert:
                chart.notes.insert(i, Note(*row))
        else:
            discarded = set(remove)
            keep = iter(n for i, n in enumerate(chart.notes) if i not in discarded)
            additions = dict(insert)
            size = len(chart.notes) - len(remove) + len(insert)
            chart.notes = [Note(*additions[i]) if i in additions else next(keep) for i in range(size)]
    if "notes" in snap or snap.get("patches"):
        chart.reindex()
    if "effects" in snap:
        project.effects = [EffectCue.from_dict(x) for x in snap["effects"]]
        project.sort_effects()
    if "clips" in snap:
        project.clips = [MediaClip.from_dict(x) for x in snap["clips"]]
        project.sync_media_paths()
    if "theme" in snap:
        project.theme = Theme.from_dict(copy.deepcopy(snap["theme"]))
    if "render" in snap:
        project.render = RenderSettings.from_dict(snap["render"])


def note_rows(chart: Chart, notes) -> list[tuple[int, tuple]]:
    """Small edits use the time index. Large selections use one linear scan."""
    if len(notes) < 32:
        return sorted((i, n.values()) for n in notes if (i := chart.index_of(n)) >= 0)
    selected = set(notes)
    return [(i, n.values()) for i, n in enumerate(chart.notes) if n in selected]



def note_patch(src, dest):
    return {"patches": [([i for i, _ in src], dest)]}
