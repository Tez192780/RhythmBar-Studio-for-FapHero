"""连续手势以按下时的原值为基准，避免往返拖动产生累计误差。"""
from __future__ import annotations

from typing import TYPE_CHECKING

from ..model import EffectCue

if TYPE_CHECKING:
    from ..doc import Doc


def copy_selected(doc: Doc) -> list[dict]:
    """Keep simultaneous effects grouped, including only selected members of each cue."""
    items = []
    for i, cue in enumerate(doc.project.effects):
        specs = [spec.to_dict() for j, spec in enumerate(cue.specs) if doc.state.effect_selected(i, j)]
        if specs:
            items.append({"t": cue.t, "specs": specs})
    return sorted(items, key=lambda item: item["t"])


def paste(doc: Doc, items: list[dict], at_ms: float) -> None:
    before = doc.effect_snapshot()
    anchor = items[0]["t"]
    added = []
    for item in items:
        cue = EffectCue.from_dict(item)
        cue.t = max(0.0, at_ms) + (item["t"] - anchor)
        added.append(cue)
    doc.project.effects.extend(added)
    doc.project.sort_effects()
    doc.clear_selection()
    indices = {cue: i for i, cue in enumerate(doc.project.effects)}
    doc.state.select_effects((indices[cue], j) for cue in added for j in range(len(cue.specs)))
    doc.commit_external("粘贴特效", before)


def remove_selected(doc: Doc) -> None:
    before = doc.effect_snapshot()
    for i, cue in enumerate(doc.project.effects):
        cue.specs = [spec for j, spec in enumerate(cue.specs) if not doc.state.effect_selected(i, j)]
    doc.project.effects[:] = [cue for cue in doc.project.effects if cue.specs]
    doc.state.select_effects(())
    doc.commit_external("删除选中特效", before)


class EffectDrag:
    def __init__(self, doc: Doc, resize: bool, *, single: bool = False):
        self.doc = doc
        self.resize = resize
        self.source = self.cue = doc.project.effects[doc.state.selected_effect]
        self.before = doc.effect_snapshot()
        self.order = list(doc.project.effects)
        self.start = self.source.t
        self.index = max(0, doc.state.selected_spec)
        self.spec = self.source.specs[self.index]
        self.duration = self.spec.dur_ms
        self.single = single and len(self.source.specs) > 1

    def update(self, delta_ms: float, snap=None) -> bool:
        project = self.doc.project
        if self.cue not in project.effects or self.spec not in self.cue.specs:
            return False  # 工程切换或撤销已重建特效点。
        if self.resize:
            self.spec.dur_ms = (min(20000, max(1, round(self.duration + delta_ms)))
                                if delta_ms else self.duration)
            project.invalidate_effects()
            return True

        target = max(0.0, self.start + delta_ms)
        if snap and delta_ms:
            target = max(0.0, snap(target))
        # 拖单条离开原点时才拆分，拖回原点恢复原顺序，不产生多余历史。
        project.effects[:] = self.order
        if self.single and target != self.start:
            if self.cue is self.source:
                self.source.specs.remove(self.spec)
                self.cue = EffectCue(target, [self.spec])
            project.effects.append(self.cue)
            self.doc.state.selected_spec = 0
        elif self.cue is not self.source:
            self.source.specs.insert(self.index, self.spec)
            self.cue = self.source
            self.doc.state.selected_spec = self.index
        self.cue.t = target
        project.sort_effects()
        self.doc.state.selected_effect = project.effects.index(self.cue)
        return True

    def finish(self) -> None:
        if self.cue in self.doc.project.effects:
            label = "修改特效时长" if self.resize else "移动特效点"
            self.doc.commit_external(label, self.before)
