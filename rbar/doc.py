"""编辑文档：工程 + 撤销栈 + 编辑器视图状态。"""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QObject, Signal

from .core import changes
from .core.history import UndoStack
from .model import Note, Project


@dataclass
class EditorState:
    """纯界面状态（不进工程、不进撤销栈）。"""

    snap_on: bool = True
    snap_divisor: float = 4.0        # 每拍切多少格；4 = 十六分音符
    current_lane: int = 0            # 当前绘制的行
    selected_effect: int = -1         # 选中的特效点序号（-1 = 无）
    selected_spec: int = -1           # 当前特效点内的单条特效
    extra_effects: set[tuple[int, int]] = field(default_factory=set)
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

    def select_effects(self, items) -> None:
        chosen = iter(items)
        self.selected_effect, self.selected_spec = next(chosen, (-1, -1))
        self.extra_effects = set(chosen)

    def effect_selected(self, cue: int, spec: int) -> bool:
        return (cue, spec) == (self.selected_effect, self.selected_spec) or (cue, spec) in self.extra_effects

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
        self.selection: set[Note] = set()
        self._dirty = False
        self._pending: dict | None = None

        self._clean_revision = self.undo_stack.revision
        self._pending_notes = None
        self.note_revision = 0
        self.last_changes = changes.ChangeSet()

    @property
    def undo_stack(self) -> UndoStack:
        return self.project.undo_stack

    def _notify(self, label, fields):
        self.last_changes = changes.ChangeSet(fields)
        if self.last_changes.notes_changed:
            self.note_revision += 1
        if "effects" in self.last_changes:
            self.project.invalidate_effects()
        self.changed.emit(label)

    def snapshot(self, include_theme=False, include_clips=False, include_render=False) -> dict:
        return changes.snapshot(self.project, include_theme, include_clips, include_render)

    def _restore(self, snap: dict) -> None:
        changes.restore(self.project, snap)
        if "effect_index" in snap:
            self.state.selected_effect = snap["effect_index"]
        if "effects" in snap:
            self.state.extra_effects.clear()
            self.state.selected_spec = snap.get("spec_index", self.state.selected_spec)
            if not 0 <= self.state.selected_effect < len(self.project.effects):
                self.state.selected_effect = self.state.selected_spec = -1
            elif self.state.selected_spec >= len(self.project.effects[self.state.selected_effect].specs):
                self.state.selected_spec = -1
        if "clips" in snap and not self.project.clip_by_id(self.state.selected_clip_id):
            self.state.selected_clip_id = ""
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
        if "effects" in fields and "effect_index" in before:
            fields.update(("effect_index", "spec_index"))
        self.undo_stack.push(label, {k: before[k] for k in fields}, {k: after[k] for k in fields})
        self._mark_dirty(True)
        if emit:
            self._notify(label, fields)

    def _rows(self, notes):
        return changes.note_rows(self.project.chart, notes)

    def _record_rows(self, label, old, new):
        self._record(label, changes.note_patch(new, old), changes.note_patch(old, new))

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

    def effect_snapshot(self) -> dict:
        return {"effects": [e.to_dict() for e in self.project.effects],
                "effect_index": self.state.selected_effect,
                "spec_index": self.state.selected_spec}

    def commit_external(self, label: str, before: dict, *, emit=True) -> None:
        """Submit a mixed snapshot or an effects-only live edit."""
        if "clips" in before:
            self.project.sync_media_paths()
        if "notes" in before:
            self.project.chart.sort()
            after = self.snapshot("theme" in before, "clips" in before, "render" in before)
        else:
            after = self.effect_snapshot()
            if before["effects"] == after["effects"]:
                return
        self._record(label, before, after, emit)

    # ------------------------------------------------------------- 选择
    def set_selection(self, notes) -> None:
        new = set(notes)
        if new:
            self.state.select_effects(())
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
