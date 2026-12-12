"""历史栈只负责记录、分支和游标，不直接修改工程。"""
from __future__ import annotations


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
