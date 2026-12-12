"""编辑文档：工程 + 撤销栈 + 编辑器视图状态。"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field

from PySide6.QtCore import QObject, Signal

from .model import Note, Project, UndoStack
from .timing import TimeMap
from .theme import Theme


@dataclass
class EditorState:
    """纯界面状态（不进工程、不进撤销栈）。"""

    snap_on: bool = True
    snap_divisor: float = 4.0        # 每拍切多少格；4 = 十六分音符
    current_lane: int = 0            # 当前绘制的行
    selected_effect: int = -1         # 选中的特效点序号（-1 = 无）
    selected_clip_id: str = ""        # 选中的媒体片段（BPM/偏移/切分目标）
    tool: str = "select"             # select = 选择/拖拽；draw = 放置音符；range = 框选区间
    loop_on: bool = False
    loop_a: float = 0.0
    loop_b: float = 0.0
    loop_armed: bool = False       # 已按 L 设好起点，下一次 L 设终点
    sel_t0: float = 0.0              # 区间选择（在标尺/波形处拖出来的时间区间）
    sel_t1: float = 0.0
    follow: bool = True
    tap_quantize: bool = True
    show_waveform: bool = True
    show_spectrum: bool = True       # 时间轴上的频谱图（对音用）
    show_video: bool = True          # 时间轴上的参考视频胶片条
    view_t0: float = 0.0             # 视图左边缘对应的时间
    px_per_ms: float = 0.22
    last_tap: list[float] = field(default_factory=list)
    # 区间填充上次用过的参数（下次开对话框沿用）
    fill_mode: str = "beat"
    fill_beats: float = 0.25
    fill_ms: float = 125.0
    fill_alt: bool = False

    # ------------------------------------------------------------ 区间选择
    def has_range(self) -> bool:
        return self.sel_t1 - self.sel_t0 > 20.0

    def set_range(self, a: float, b: float) -> None:
        self.sel_t0, self.sel_t1 = (a, b) if a <= b else (b, a)

    def clear_range(self) -> None:
        self.sel_t0 = self.sel_t1 = 0.0


class Doc(QObject):
    """一个打开的工程；所有改动都通过这里，自动记录撤销。"""

    changed = Signal(str)            # 参数：改动标签
    selectionChanged = Signal()
    dirtyChanged = Signal(bool)
    audioNeedsReload = Signal()

    def __init__(self, project: Project | None = None, parent=None):
        super().__init__(parent)
        self.project = project or Project()
        self.state = EditorState()
        self.undo_stack = UndoStack()
        self.selection: set[Note] = set()
        self._dirty = False
        self._pending: dict | None = None

        self._clean_revision = self.undo_stack.revision
        self._pending_notes = None
        self.note_revision = 0
        self.last_changes: set[str] = set()

    def _notify(self, label, fields):
        self.last_changes = set(fields)
        if self.last_changes & {"notes", "patches"}:
            self.note_revision += 1
        if "effects" in self.last_changes:
            self.project.invalidate_effects()
        self.changed.emit(label)

    def snapshot(self, include_theme=False, include_clips=False, include_render=False) -> dict:
        """复杂编辑的兜底快照；提交时剔除未变化的域。"""
        project = self.project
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

    def _restore(self, snap: dict) -> None:
        chart = self.project.chart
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
            from .model import EffectCue
            self.project.effects = [EffectCue.from_dict(x) for x in snap["effects"]]
            self.project.sort_effects()
            if not 0 <= self.state.selected_effect < len(self.project.effects):
                self.state.selected_effect = -1
        if "clips" in snap:
            from .model import MediaClip
            self.project.clips = [MediaClip.from_dict(x) for x in snap["clips"]]
            self.project.sync_media_paths()
            if not self.project.clip_by_id(self.state.selected_clip_id):
                self.state.selected_clip_id = ""
        if "theme" in snap:
            self.project.theme = Theme.from_dict(copy.deepcopy(snap["theme"]))
        if "render" in snap:
            from .model import RenderSettings
            self.project.render = RenderSettings.from_dict(snap["render"])
        self.selection.clear()
        self._mark_dirty(self._clean_revision != self.undo_stack.revision)
        self._notify("撤销", snap.keys() - {"_rev"})
        self.selectionChanged.emit()
        if "clips" in snap:
            self.audioNeedsReload.emit()

    def undo(self) -> None:
        r = self.undo_stack.undo()
        if r:
            self._restore(r[1])

    def redo(self) -> None:
        r = self.undo_stack.redo()
        if r:
            self._restore(r[1])

    def can_undo(self) -> bool:
        return self.undo_stack.can_undo()

    def can_redo(self) -> bool:
        return self.undo_stack.can_redo()

    # --------------------------------------------------------- 历史面板
    def history(self) -> list[tuple[str, bool]]:
        """[(操作名, 是否为当前状态), ...]，第一项是初始状态。"""
        return self.undo_stack.history()

    def history_index(self) -> int:
        return self.undo_stack.current_index()

    def jump_to_history(self, index: int) -> None:
        """跳到历史中的某个状态（历史面板点击）。"""
        r = self.undo_stack.jump(index)
        if r:
            self._restore(r[1])

    def _record(self, label, before, after, emit=True):
        fields = {k for k in before if before[k] != after[k]}
        if not fields:
            return
        self.undo_stack.push(label, {k: before[k] for k in fields}, {k: after[k] for k in fields})
        self._mark_dirty(True)
        if emit:
            self._notify(label, fields)

    def _rows(self, notes) -> list[tuple[int, tuple]]:
        """Small edits use the time index. Large selections use one linear scan."""
        chart = self.project.chart
        if len(notes) < 32:
            return sorted((i, n.values()) for n in notes if (i := chart.index_of(n)) >= 0)
        selected = set(notes)
        return [(i, n.values()) for i, n in enumerate(chart.notes) if n in selected]

    def _record_rows(self, label, old, new):
        def patch(src, dest):
            return {"patches": [([i for i, _ in src], dest)]}
        self._record(label, patch(new, old), patch(old, new))

    def add_notes(self, label: str, notes: list[Note]) -> None:
        if len(notes) == 1:
            self.project.chart.add(notes[0])
        elif notes:
            self.project.chart.add_many(notes)
        self.record_added(label, notes)

    def record_added(self, label: str, notes: list[Note]) -> None:
        self._record_rows(label, [], self._rows(notes))

    def remove_notes(self, label, notes):
        old = self._rows(notes)
        self.project.chart.remove_many(notes)
        self._record_rows(label, old, [])

    def begin_notes(self, notes):
        targets = list(notes)
        self._pending_notes = (targets, self._rows(targets))

    def change_notes(self, label: str, fn) -> None:
        self.begin_notes(self.selection)
        fn()
        self.commit(label)

    def edit(self, label: str, fn, *, emit=True, include_theme=False,
             include_clips=False, include_render=False) -> None:
        before = self.snapshot(include_theme, include_clips, include_render)
        fn()
        self.commit_external(label, before, emit=emit)

    def begin(self, include_clips=False) -> None:
        self._pending = self.snapshot(include_clips=include_clips)

    def commit(self, label: str) -> None:
        if self._pending_notes is not None:
            targets, old = self._pending_notes
            self._pending_notes = None
            self.project.chart.sort()
            self._record_rows(label, old, self._rows(targets))
        elif self._pending is not None:
            before, self._pending = self._pending, None
            self.commit_external(label, before)

    def cancel(self) -> None:
        self._pending = self._pending_notes = None

    def commit_external(self, label: str, before: dict, *, emit=True) -> None:
        """Submit a mixed snapshot or an effects-only live edit."""
        if "clips" in before:
            self.project.sync_media_paths()
        if "notes" in before:
            self.project.chart.sort()
            after = self.snapshot("theme" in before, "clips" in before, "render" in before)
        else:
            after = {"effects": [e.to_dict() for e in self.project.effects]}
        self._record(label, before, after, emit)

    # ------------------------------------------------------------- 选择
    def set_selection(self, notes) -> None:
        new = set(notes)
        if new == self.selection:
            return
        self.selection = new
        self.selectionChanged.emit()

    def add_to_selection(self, notes) -> None:
        self.selection |= set(notes)
        self.selectionChanged.emit()

    def clear_selection(self) -> None:
        if self.selection:
            self.selection.clear()
            self.selectionChanged.emit()

    # ------------------------------------------------------------- 脏标记
    @property
    def dirty(self) -> bool:
        return self._dirty

    def _mark_dirty(self, v: bool) -> None:
        if self._dirty != v:
            self._dirty = v
            self.dirtyChanged.emit(v)

    def mark_clean(self) -> None:
        self._clean_revision = self.undo_stack.revision
        self._mark_dirty(False)

    def touch(self, label: str = "修改", field: str = "visual") -> None:
        """非撤销式改动（例如外观参数实时调节）。"""
        self._clean_revision = None
        self._mark_dirty(True)
        self._notify(label, {field})
