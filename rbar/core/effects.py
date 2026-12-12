"""连续手势以按下时的原值为基准，避免往返拖动产生累计误差。"""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..doc import Doc


class EffectDrag:
    def __init__(self, doc: Doc, resize: bool):
        self.doc = doc
        self.resize = resize
        self.cue = doc.project.effects[doc.state.selected_effect]
        self.before = doc.effect_snapshot()
        self.order = list(doc.project.effects)
        self.start = self.cue.t
        self.duration = self.cue.dur_ms
        self.lengths = [spec.dur_ms for spec in self.cue.specs]

    def update(self, delta_ms: float, snap=None) -> bool:
        project = self.doc.project
        if self.cue not in project.effects:
            return False  # 工程切换或撤销已重建特效点。
        if self.resize:
            duration = min(20000, max(1, round(self.duration + delta_ms)))
            for spec, original in zip(self.cue.specs, self.lengths):
                spec.dur_ms = (original if not delta_ms else
                               max(1, round(original * duration / self.duration)))
            project.invalidate_effects()
        else:
            target = max(0.0, self.start + delta_ms)
            self.cue.t = max(0.0, snap(target)) if snap and delta_ms else target
            # 保持同一时间点的原始次序，拖过其他点再返回不会产生额外历史。
            project.effects[:] = self.order
            project.sort_effects()
            self.doc.state.selected_effect = project.effects.index(self.cue)
        return True

    def finish(self) -> None:
        if self.cue in self.doc.project.effects:
            label = "修改特效时长" if self.resize else "移动特效点"
            self.doc.commit_external(label, self.before)
