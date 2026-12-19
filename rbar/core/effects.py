"""连续手势以按下时的原值为基准，避免往返拖动产生累计误差。"""
from __future__ import annotations

from typing import TYPE_CHECKING

from ..model import EffectCue

if TYPE_CHECKING:
    from ..doc import Doc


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
