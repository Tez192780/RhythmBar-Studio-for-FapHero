"""历史栈只负责记录、分支和游标，不直接修改工程。"""
from __future__ import annotations

import logging
import math
import os


class UndoStack:
    """局部快照 + 音符增量。每次提交分配独立版本号，截断和分叉不复用保存点。"""

    def __init__(self, limit: int = 150):
        self.limit = limit
        self.revision = self._serial = 0
        self._undo: list[tuple[str, dict, dict]] = []
        self._redo: list[tuple[str, dict, dict]] = []

    def to_dict(self, relative_path) -> dict:
        """Persist the timeline and cursor, rebuilding internal revision numbers on load."""
        def snapshot(state):
            data = {key: value for key, value in state.items() if key != "_rev"}
            if "clips" in data:
                data["clips"] = [dict(clip, path=relative_path(clip["path"])) for clip in data["clips"]]
            return data

        entries = [[label, snapshot(before), snapshot(after)]
                   for label, before, after in (*self._undo, *reversed(self._redo))]
        return {"version": 1, "cursor": self.current_index(), "entries": entries}

    @classmethod
    def from_dict(cls, data, note_count: int, base: str = "") -> UndoStack:
        stack = cls()
        if data is None:
            return stack
        try:
            cursor, entries = data["cursor"], data["entries"]
            if (data.get("version") != 1 or type(cursor) is not int or not isinstance(entries, list)
                    or not 0 <= cursor <= len(entries) <= stack.limit):
                raise ValueError("无效的历史版本、位置或条数")
            fields = {"notes", "patches", "timemap", "theme", "render", "effects", "clips",
                      "effect_index", "spec_index"}
            for label, before, after in entries:
                if (not isinstance(label, str) or not before or before.keys() != after.keys()
                        or not before.keys() <= fields):
                    raise ValueError("无效的历史记录")
                stack.push(label, before, after)
            if stack.current_index() != len(entries):
                raise ValueError("空历史记录")
            while stack.current_index() > cursor:
                stack.undo()
            # Validate both paths starting at the saved state, including the inverse patches.
            for branch, backward, forward in ((stack._undo, 1, 2), (stack._redo, 2, 1)):
                count = note_count
                for entry in reversed(branch):
                    previous = count
                    count = _validate_snapshot(entry[backward], count, base)
                    if _validate_snapshot(entry[forward], count, base) != previous:
                        raise ValueError("音符增量无法还原")
        except (AttributeError, IndexError, KeyError, TypeError, ValueError, OverflowError) as exc:
            logging.warning("已忽略损坏的工程历史：%s", exc)
            return cls()
        return stack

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


def _validate_note(row) -> None:
    time, kind, lane, duration, side, clip = row
    if (not math.isfinite(time) or not math.isfinite(duration) or duration < 0
            or not isinstance(kind, str) or not isinstance(clip, str)
            or type(lane) is not int or type(side) is not int):
        raise ValueError("历史中的音符无效")


def _validate_snapshot(state: dict, count: int, base: str) -> int:
    # Import locally because the project model also owns its undo stack.
    from ..model import EffectCue, MediaClip, RenderSettings
    from ..theme import Theme
    from ..timing import TimeMap

    if "notes" in state:
        for row in state["notes"]:
            _validate_note(row)
        count = len(state["notes"])
    for remove, insert in state.get("patches", ()):
        for indices, size in ((remove, count), ([i for i, _ in insert], count - len(remove) + len(insert))):
            if (list(indices) != sorted(set(indices))
                    or any(type(i) is not int or not 0 <= i < size for i in indices)):
                raise ValueError("历史中的音符位置无效")
        for _, row in insert:
            _validate_note(row)
        count += len(insert) - len(remove)
    for key in ("effect_index", "spec_index"):
        if key in state and type(state[key]) is not int:
            raise ValueError("历史中的特效位置无效")
    for cue in state.get("effects", ()):
        effect = EffectCue.from_dict(cue)
        if not math.isfinite(effect.t) or any(not math.isfinite(s.dur_ms) or not math.isfinite(s.intensity)
                                              for s in effect.specs):
            raise ValueError("历史中的特效无效")
    for clip in state.get("clips", ()):
        MediaClip.from_dict(clip)
        if base and clip["path"] and not os.path.isabs(clip["path"]):
            clip["path"] = os.path.normpath(os.path.join(base, clip["path"]))
    for key, model in (("timemap", TimeMap), ("theme", Theme), ("render", RenderSettings)):
        if key in state:
            model.from_dict(state[key])
    return count
