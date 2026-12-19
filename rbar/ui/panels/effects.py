"""特效面板。"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSignalBlocker, QTimer, Signal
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
    specSelected = Signal()
    createRequested = Signal()     # 在播放头处新建（主窗口负责统一快照）

    def __init__(self, doc: Doc, parent=None):
        super().__init__(parent)
        self.doc = doc
        self._loading = False
        self._pend: dict | None = None
        self._pend_label = "编辑特效"
        self._spec_sig: tuple = ()
        self._duration_fields: list[QDoubleSpinBox] = []
        self._reveal_timer = QTimer(self)
        self._reveal_timer.setSingleShot(True)
        self._reveal_timer.timeout.connect(self._reveal_spec)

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

        tip = QLabel(tr("拖菱形移动整组，拖色条移动单条，拖右端调整该条时长。Alt 临时关闭吸附。"))
        tip.setWordWrap(True)
        tip.setStyleSheet("color:#8b949e;")
        root.addWidget(tip)
        root.addStretch(1)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.scroll = _scroll(inner)
        lay.addWidget(self.scroll)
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
        self._highlight_spec()
        if self.doc.state.selected_spec >= 0:
            self._reveal_timer.start(0)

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

    def _reveal_spec(self) -> None:
        index = self.doc.state.selected_spec
        if 0 <= index < self.spec_box.count():
            self.scroll.ensureWidgetVisible(self.spec_box.itemAt(index).widget(), 0, 8)

    def _highlight_spec(self) -> None:
        for i in range(self.spec_box.count()):
            box = self.spec_box.itemAt(i).widget()
            state = self.doc.state
            border = "#ffd166" if state.effect_selected(state.selected_effect, i) else "#333a42"
            box.setStyleSheet(f"QGroupBox {{ margin-top:0; padding-top:0; border:1px solid {border}; }}")

    def eventFilter(self, obj, event):
        if not self._loading and event.type() in (QEvent.MouseButtonPress, QEvent.FocusIn):
            index = obj.property("specIndex")
            if index is not None and (index != self.doc.state.selected_spec or self.doc.state.extra_effects):
                self.doc.state.select_effects([(self.doc.state.selected_effect, index)])
                self.doc.clear_selection()
                self._highlight_spec()
                self._refresh_title()
                self.specSelected.emit()
        return super().eventFilter(obj, event)

    def _refresh_title(self) -> None:
        cue = self._cue()
        cues = self.doc.project.effects
        self.btn_del.setEnabled(cue is not None)
        if cue is None:
            self.lbl_title.setText(
                trf("未选中特效点（工程里共 {n} 个）。双击时间轴「特效轨」空白处新建。",
                    n=len(cues)))
            return
        if self.doc.state.extra_effects:
            self.lbl_title.setText(trf("已选中 {n} 条特效", n=len(self.doc.state.extra_effects) + 1))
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
        for widget in (box, *box.findChildren(QWidget)):
            widget.setProperty("specIndex", i)
            widget.installEventFilter(self)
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
        self.doc.state.extra_effects.clear()
        self._live()

    def _set_spec(self, spec, attr: str, value, one_shot: bool = False) -> None:
        if self._loading:
            return
        if one_shot:
            self.finish_edit()
            before = self.doc.effect_snapshot()
            setattr(spec, attr, value)
            self.doc.commit_external("修改特效参数", before)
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
        self.finish_edit()
        before = self.doc.effect_snapshot()
        cue.specs.append(spec)
        self.doc.state.select_effects([(self.doc.state.selected_effect, len(cue.specs) - 1)])
        self.doc.commit_external("添加特效", before)
        self.sync()
        self.specSelected.emit()
        self.changed.emit()

    def remove_spec(self, spec) -> None:
        cue = self._cue()
        if cue is None or len(cue.specs) <= 1:
            return
        self.finish_edit()
        before = self.doc.effect_snapshot()
        index = cue.specs.index(spec)
        cue.specs.remove(spec)
        self.doc.state.select_effects([(self.doc.state.selected_effect, min(index, len(cue.specs) - 1))])
        self.doc.commit_external("移除特效", before)
        self.sync()
        self.specSelected.emit()
        self.changed.emit()

    def delete_selected_spec(self) -> None:
        cue = self._cue()
        index = self.doc.state.selected_spec
        if cue is None or not 0 <= index < len(cue.specs):
            return
        if len(cue.specs) == 1:
            self.delete_current()
        else:
            self.remove_spec(cue.specs[index])

    def delete_current(self) -> None:
        cue = self._cue()
        if cue is None:
            return
        self.finish_edit()
        before = self.doc.effect_snapshot()
        self.doc.project.effects.remove(cue)
        self.doc.state.select_effects(())
        self.doc.commit_external("删除特效点", before)
        self.sync()
        self.changed.emit()

    def create(self, t_ms: float) -> int:
        """在 t_ms 处新建一个特效点（默认带一条「全屏闪白」）。"""
        cue = EffectCue(float(t_ms))
        self.cb_kind.setCurrentIndex(self.cb_kind.findData("flash"))

        self.finish_edit()
        before = self.doc.effect_snapshot()
        self.doc.clear_selection()
        self.doc.project.effects.append(cue)
        self.doc.project.sort_effects()
        self.doc.state.select_effects([(self.doc.project.effects.index(cue), 0)])
        self.doc.commit_external("新建特效点", before)
        self.sync()
        self.specSelected.emit()
        self.changed.emit()
        return int(self.doc.state.selected_effect)
