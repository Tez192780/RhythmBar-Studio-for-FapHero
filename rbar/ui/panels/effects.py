"""特效面板。"""

from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QPushButton,
    QVBoxLayout, QWidget,
)
from ...doc import Doc
from ...i18n import tr, trf
from ...model import EFFECT_DEFAULT_DUR, EFFECT_KINDS, EffectCue, EffectSpec
from ..widgets import ColorButton, _scroll, _row, _clear_layout


class EffectPanel(QWidget):
    """右侧「特效」页：编辑特效轨上当前选中的特效点。

    一个特效点（EffectCue）可以同时挂多条特效（EffectSpec）；
    「判定点扩散」「全屏闪白」等都在这里配置。
    """

    changed = Signal()             # 数据已改，时间轴 / 预览需要重画
    createRequested = Signal()     # 在播放头处新建（主窗口负责统一快照）

    def __init__(self, doc: Doc, parent=None):
        super().__init__(parent)
        self.doc = doc
        self._loading = False
        self._pend: dict | None = None
        self._pend_label = "编辑特效"
        self._spec_sig: tuple = ()
        self._duration_fields: list[QDoubleSpinBox] = []

        inner = QWidget()
        root = QVBoxLayout(inner)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        self.lbl_title = QLabel()
        self.lbl_title.setWordWrap(True)
        self.lbl_title.setStyleSheet("color:#c9a8ff;")
        root.addWidget(self.lbl_title)

        bar = QHBoxLayout()
        self.btn_new = QPushButton(tr("在播放头新建"))
        self.btn_new.clicked.connect(self.createRequested.emit)
        self.btn_del = QPushButton(tr("删除特效点"))
        self.btn_del.clicked.connect(self.delete_current)
        bar.addWidget(self.btn_new)
        bar.addWidget(self.btn_del)
        root.addLayout(bar)

        self.box_cue = QGroupBox(tr("特效点"))
        f = QFormLayout(self.box_cue)
        self.sp_t = QDoubleSpinBox()
        self.sp_t.setRange(0, 3600000)
        self.sp_t.setDecimals(0)
        self.sp_t.setSuffix(" ms")
        self.sp_t.valueChanged.connect(self._apply_t)
        self.sp_t.editingFinished.connect(lambda: self._end_edit("移动特效点"))
        f.addRow(tr("时间"), self.sp_t)
        root.addWidget(self.box_cue)

        self.box_specs = QGroupBox(tr("包含的特效"))
        sv = QVBoxLayout(self.box_specs)
        sv.setSpacing(6)
        self.spec_box = QVBoxLayout()
        self.spec_box.setSpacing(6)
        sv.addLayout(self.spec_box)
        add = QHBoxLayout()
        self.cb_kind = QComboBox()
        for key, label in EFFECT_KINDS.items():
            self.cb_kind.addItem(tr(label), key)
        b_add = QPushButton(tr("添加"))
        b_add.clicked.connect(self.add_spec)
        add.addWidget(self.cb_kind, 1)
        add.addWidget(b_add)
        sv.addLayout(add)
        root.addWidget(self.box_specs)

        tip = QLabel(tr("拖动菱形或色条移动特效点，按住 Alt 可临时关闭吸附。拖动右端调节时长，叠加的特效按比例缩放。"))
        tip.setWordWrap(True)
        tip.setStyleSheet("color:#8b949e;")
        root.addWidget(tip)
        root.addStretch(1)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(_scroll(inner))
        self.refresh()

    # ------------------------------------------------------------- 基础
    def _cue(self):
        cues = self.doc.project.effects
        idx = int(getattr(self.doc.state, "selected_effect", -1))
        if 0 <= idx < len(cues):
            return cues[idx]
        return None

    def _spec_sig_now(self) -> tuple:
        cue = self._cue()
        if cue is None:
            return ()
        return tuple((s.kind, id(s)) for s in cue.specs)

    # ------------------------------------------------------------- 撤销
    def _begin_edit(self, label: str) -> None:
        if self._pend is None:
            self._pend = self.doc.effect_snapshot()
        self._pend_label = label

    def cancel_edit(self):
        self._pend = None

    def finish_edit(self):
        self._end_edit()

    def _end_edit(self, label: str = "") -> None:
        if self._pend is None:
            return
        before, self._pend = self._pend, None
        self.doc.commit_external(label or self._pend_label, before)
        self.changed.emit()

    def _live(self) -> None:
        """连续编辑只重画；editingFinished 一次性提交历史和脏状态。"""
        self.doc.project.invalidate_effects()
        self.changed.emit()
        self._refresh_title()

    # ------------------------------------------------------------- 刷新
    def refresh(self) -> None:
        """完整重建（切换选中特效点 / 结构变化时）。"""
        self._loading = True
        cue = self._cue()
        cues = self.doc.project.effects
        has = cue is not None
        self.btn_del.setEnabled(has)
        self.box_cue.setEnabled(has)
        self.box_specs.setEnabled(has)
        if cue is not None:
            self.sp_t.blockSignals(True)
            self.sp_t.setValue(float(cue.t))
            self.sp_t.blockSignals(False)
        self._rebuild_specs(cue)
        self._loading = False
        self._refresh_title()

    def sync(self) -> None:
        """轻量同步：只在特效列表结构变了时才重建控件。"""
        cue = self._cue()
        if self._spec_sig_now() != self._spec_sig:
            self.refresh()
            return
        if cue is not None:
            self.sp_t.blockSignals(True)
            self.sp_t.setValue(float(cue.t))
            self.sp_t.blockSignals(False)
            for field, spec in zip(self._duration_fields, cue.specs):
                with QSignalBlocker(field):
                    field.setValue(spec.dur_ms)
        self._refresh_title()

    def _refresh_title(self) -> None:
        cue = self._cue()
        cues = self.doc.project.effects
        self.btn_del.setEnabled(cue is not None)
        if cue is None:
            self.lbl_title.setText(
                trf("未选中特效点（工程里共 {n} 个）。双击时间轴「特效轨」空白处新建。",
                    n=len(cues)))
            return
        self.lbl_title.setText(
            trf("特效点 #{i} @ {t:.2f}s · {n} 条特效",
                i=int(self.doc.state.selected_effect) + 1,
                t=float(cue.t) / 1000.0, n=len(cue.specs)))

    def _rebuild_specs(self, cue) -> None:
        self._duration_fields.clear()
        _clear_layout(self.spec_box)
        self._spec_sig = self._spec_sig_now()
        if cue is None:
            return
        for i, spec in enumerate(list(cue.specs)):
            self.spec_box.addWidget(self._spec_widget(cue, i, spec))

    def _spec_widget(self, cue, i: int, spec) -> QWidget:
        box = QGroupBox()
        box.setStyleSheet('QGroupBox { margin-top:0; padding-top:0; }')
        f = QFormLayout(box)
        kind = QComboBox()
        for key, label in EFFECT_KINDS.items():
            kind.addItem(tr(label), key)
        if kind.findData(spec.kind) < 0:
            kind.addItem(spec.kind, spec.kind)
        kind.setCurrentIndex(kind.findData(spec.kind))
        f.addRow(trf("特效 {n}", n=i + 1), kind)
        sp_dur = QDoubleSpinBox()
        self._duration_fields.append(sp_dur)
        sp_dur.setRange(1, 20000)
        sp_dur.setDecimals(0)
        sp_dur.setSuffix(" ms")
        sp_dur.setValue(float(spec.dur_ms))
        sp_dur.valueChanged.connect(lambda v, s=spec: self._set_spec(s, "dur_ms", float(v)))
        sp_dur.editingFinished.connect(lambda: self._end_edit("修改特效时长"))
        sp_int = QDoubleSpinBox()
        sp_int.setRange(0.0, 3.0)
        sp_int.setSingleStep(0.05)
        sp_int.setDecimals(2)
        sp_int.setValue(float(spec.intensity))
        sp_int.valueChanged.connect(lambda v, s=spec: self._set_spec(s, "intensity", float(v)))
        sp_int.editingFinished.connect(lambda: self._end_edit("修改特效强度"))
        cb_color = ColorButton(spec.color)
        cb_color.setEnabled(spec.kind != "shake")
        kind.currentIndexChanged.connect(lambda: cb_color.setEnabled(kind.currentData() != "shake"))
        kind.currentIndexChanged.connect(lambda: self._change_kind(spec, kind.currentData()))
        cb_color.colorChanged.connect(
            lambda c, s=spec: self._set_spec(s, "color", str(c), one_shot=True))
        b_del = QPushButton(tr("移除"))
        b_del.setEnabled(len(cue.specs) > 1)
        b_del.clicked.connect(lambda *_, s=spec: self.remove_spec(s))
        f.addRow(tr("时长"), sp_dur)
        f.addRow(tr("强度"), sp_int)
        f.addRow(tr("颜色"), _row(cb_color, b_del))
        return box

    # ------------------------------------------------------------- 编辑
    def _apply_t(self, *_) -> None:
        if self._loading:
            return
        cue = self._cue()
        if cue is None:
            return
        self._begin_edit("移动特效点")
        cue.t = float(self.sp_t.value())
        self.doc.project.sort_effects()
        self.doc.state.selected_effect = self.doc.project.effects.index(cue)
        self._live()

    def _set_spec(self, spec, attr: str, value, one_shot: bool = False) -> None:
        if self._loading:
            return
        if one_shot:
            self.doc.edit("修改特效参数",
                          lambda: setattr(spec, attr, value))
            self.changed.emit()
            return
        self._begin_edit("编辑特效")
        setattr(spec, attr, value)
        self._live()

    def _change_kind(self, spec, kind: str) -> None:
        cue = self._cue()
        if self._loading or not cue or spec not in cue.specs or kind == spec.kind:
            return
        self.finish_edit()
        before = self.doc.effect_snapshot()
        spec.kind = kind
        self._spec_sig = self._spec_sig_now()
        self.doc.commit_external("修改特效类型", before)
        self.changed.emit()

    def add_spec(self) -> None:
        cue = self._cue()
        if cue is None:
            return
        kind = self.cb_kind.currentData() or "flash"
        spec = EffectSpec(kind, EFFECT_DEFAULT_DUR[kind])
        self.doc.edit("添加特效", lambda: cue.specs.append(spec))
        self.refresh()
        self.changed.emit()

    def remove_spec(self, spec) -> None:
        cue = self._cue()
        if cue is None or len(cue.specs) <= 1:
            return
        self.doc.edit("移除特效", lambda: cue.specs.remove(spec))
        self.refresh()
        self.changed.emit()

    def delete_current(self) -> None:
        cue = self._cue()
        if cue is None:
            return
        def fn():
            if cue in self.doc.project.effects:
                self.doc.project.effects.remove(cue)
            self.doc.state.selected_effect = min(
                int(self.doc.state.selected_effect), len(self.doc.project.effects) - 1)
        self.doc.edit("删除特效点", fn)
        self.refresh()
        self.changed.emit()

    def create(self, t_ms: float) -> int:
        """在 t_ms 处新建一个特效点（默认带一条「全屏闪白」）。"""
        cue = EffectCue(float(t_ms))
        self.cb_kind.setCurrentIndex(self.cb_kind.findData("flash"))

        def fn():
            self.doc.project.effects.append(cue)
            self.doc.project.sort_effects()
            self.doc.state.selected_effect = self.doc.project.effects.index(cue)
        self.doc.edit("新建特效点", fn)
        self.refresh()
        self.changed.emit()
        return int(self.doc.state.selected_effect)
