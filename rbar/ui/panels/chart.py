"""BPM面板。"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox,
    QHBoxLayout, QHeaderView, QLabel, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)
from ...doc import Doc
from ...i18n import tr, trf
from ...model import BpmSegment
from ..widgets import FloatSlider, ColorButton, _scroll, _row


class ChartPanel(QWidget):
    """谱面设置：BPM 段、offset、吸附、流速、流向。"""

    changed = Signal()
    renderChanged = Signal()
    seekRequested = Signal(float)
    tapRequested = Signal()
    autoBpmRequested = Signal()
    clipSplitRequested = Signal()

    def __init__(self, doc: Doc, parent=None):
        super().__init__(parent)
        self.doc = doc
        self._loading = False
        inner = QWidget()
        root = QVBoxLayout(inner)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        # --- BPM 段
        box = QGroupBox("BPM 变速")
        v = QVBoxLayout(box)
        self.lbl_clip = QLabel("未选中音频片段")
        self.lbl_clip.setStyleSheet("color:#8b949e;")
        self.lbl_clip.setWordWrap(True)
        v.addWidget(self.lbl_clip)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["起点 (ms)", "BPM"])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setMaximumHeight(190)
        self.table.itemChanged.connect(self._on_cell)
        v.addWidget(self.table)
        btns = QHBoxLayout()
        b_add = QPushButton("在当前时间切分音视频")
        b_add.setToolTip("在当前时间把选中的视频/音频片段切成两段（链接片段一起切）")
        b_del = QPushButton("删除段")
        b_reset = QPushButton("整段统一 BPM")
        b_add.clicked.connect(self.clipSplitRequested.emit)
        b_del.clicked.connect(self.del_segment)
        b_reset.clicked.connect(self.unify_bpm)
        self.b_add, self.b_del, self.b_reset = b_add, b_del, b_reset
        btns.addWidget(b_add)
        btns.addWidget(b_del)
        btns.addWidget(b_reset)
        v.addLayout(btns)

        btns2 = QHBoxLayout()
        b_tap = QPushButton("Tap 测速（连点）")
        b_auto = QPushButton("自动检测 BPM")
        b_tap.clicked.connect(self.tapRequested.emit)
        b_auto.clicked.connect(self.autoBpmRequested.emit)
        self.b_tap, self.b_auto = b_tap, b_auto
        btns2.addWidget(b_tap)
        btns2.addWidget(b_auto)
        v.addLayout(btns2)
        root.addWidget(box)

        # --- 对齐
        box2 = QGroupBox("对齐")
        f2 = QFormLayout(box2)
        self.sp_offset = QDoubleSpinBox()
        self.sp_offset.setRange(-10_000_000, 10_000_000)
        self.sp_offset.setDecimals(1)
        self.sp_offset.setSuffix(" ms")
        self.sp_offset.setToolTip("第 1 拍（beat 0）在时间轴上的位置；只作用于当前选中的音频片段")
        self.sp_offset.valueChanged.connect(self._apply_offset)
        f2.addRow("节拍偏移", _row(self.sp_offset, self._btn_offset_from_playhead()))
        self.cb_snap = QComboBox()
        from ..timeline.constants import SNAP_CHOICES

        for label, div in SNAP_CHOICES:
            self.cb_snap.addItem(label, div)
        self.cb_snap.currentIndexChanged.connect(self._apply_snap)
        self.chk_snap = QCheckBox("吸附")
        self.chk_snap.toggled.connect(self._apply_snap)
        f2.addRow("网格", _row(self.cb_snap, self.chk_snap))
        root.addWidget(box2)

        # --- 节奏条参数
        box3 = QGroupBox("节奏条")
        f3 = QFormLayout(box3)
        self.cb_flow = QComboBox()
        self.cb_flow.addItem("右 → 左（推荐）", "rtl")
        self.cb_flow.addItem("左 → 右", "ltr")
        self.cb_flow.addItem("双侧向中心汇聚", "converge")
        self.cb_flow.currentIndexChanged.connect(self._apply_render)
        f3.addRow("流向", self.cb_flow)
        self.sl_approach = FloatSlider(0.15, 4.0, 1.0, 0.05, 2, " s")
        self.sl_approach.valueChanged.connect(self._apply_render)
        self.sl_approach.setToolTip("音符从画面边缘走到中间判定点所需时间，越小越快")
        f3.addRow("流速(走完全程)", self.sl_approach)
        self.sl_judge = FloatSlider(0.1, 0.9, 0.5, 0.01, 2)
        self.sl_judge.valueChanged.connect(self._apply_render)
        f3.addRow("判定点位置", self.sl_judge)
        self.sl_size = FloatSlider(0.15, 1.0, 0.46, 0.01, 2)
        self.sl_size.valueChanged.connect(self._apply_render)
        f3.addRow("音符大小", self.sl_size)
        self.sl_spread = FloatSlider(0.0, 0.85, 0.0, 0.01, 2)
        self.sl_spread.valueChanged.connect(self._apply_render)
        self.sl_spread.setToolTip("多种音符类型时，纵向铺开，避免叠在一条线上")
        f3.addRow("多行铺开", self.sl_spread)
        self.cb_ticks = QComboBox()
        self.cb_ticks.addItem("不显示", "off")
        self.cb_ticks.addItem("每拍刻度", "beat")
        self.cb_ticks.addItem("每小节刻度", "bar")
        self.cb_ticks.currentIndexChanged.connect(self._apply_render)
        f3.addRow("节拍刻度", self.cb_ticks)
        self.cb_bg = QComboBox()
        self.cb_bg.addItem("透明（推荐）", "transparent")
        self.cb_bg.addItem("黑底", "black")
        self.cb_bg.addItem("白底", "white")
        self.cb_bg.addItem("自定义", "color")
        self.cb_bg.currentIndexChanged.connect(self._apply_render)
        self.btn_bg = ColorButton("#000000")
        self.btn_bg.colorChanged.connect(self._apply_render)
        f3.addRow("背景", _row(self.cb_bg, self.btn_bg))

        # 判定点之后的速度：参考视频里命中后音符会「嗖」地飞走
        self.sl_post = FloatSlider(1.0, 8.0, 1.0, 0.1, 1, "×")
        self.sl_post.setToolTip("过了判定点之后的速度倍率；1 = 与判定点前一致，越大越快离场")
        self.sl_post.valueChanged.connect(self._apply_render)
        f3.addRow("判定点后流速", self.sl_post)

        # 节奏条本身的画布尺寸（哑铃之类的纵向元素需要足够的高度）
        self.sp_bar_w = QSpinBox()
        self.sp_bar_w.setRange(320, 3840)
        self.sp_bar_w.setSingleStep(10)
        self.sp_bar_w.setSuffix(" px")
        self.sp_bar_w.valueChanged.connect(self._apply_bar_size)
        self.sp_bar_h = QSpinBox()
        self.sp_bar_h.setRange(40, 600)
        self.sp_bar_h.setSingleStep(10)
        self.sp_bar_h.setSuffix(" px")
        self.sp_bar_h.valueChanged.connect(self._apply_bar_size)
        f3.addRow("条带尺寸", _row(self.sp_bar_w, self.sp_bar_h))
        self.sl_content = FloatSlider(0.30, 3.00, 1.0, 0.05, 2, "×")
        self.sl_content.setToolTip(
            "音符 / 水印 / 计数字号的整体缩放基准。调「条带尺寸」只换画布，"
            "不会把 Beat 和字体一起放大；要让内容 visibly 更大，用这个滑杆。")
        self.sl_content.valueChanged.connect(self._apply_render)
        f3.addRow("内容缩放", self.sl_content)
        root.addWidget(box3)
        root.addStretch(1)

        sa = _scroll(inner)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(sa)
        self.refresh()

    def _btn_offset_from_playhead(self) -> QWidget:
        b = QPushButton("取当前时间")
        b.setFixedWidth(88)
        b.setToolTip("把节拍偏移设为当前时间位置")
        b.clicked.connect(lambda: self.sp_offset.setValue(self._playhead_ms))
        return b

    _playhead_ms = 0.0

    def set_playhead(self, ms: float) -> None:
        self._playhead_ms = ms

    def _clip(self):
        """当前选中的音频片段；选中视频时用它链接的音频。"""
        p = self.doc.project
        c = p.clip_by_id(self.doc.state.selected_clip_id)
        if c is None:
            return None
        if c.kind == "audio":
            return c
        for x in p.linked_clips(c):
            if x.kind == "audio":
                return x
        return None

    # ---------------------------------------------------------------- 刷新
    def refresh(self) -> None:
        self._loading = True
        clip = self._clip()
        selected = self.doc.project.clip_by_id(self.doc.state.selected_clip_id)
        if clip is None:
            if selected is None:
                self.lbl_clip.setText(tr("未选中音频片段 —— 先在音频轨点击一段"))
            else:
                self.lbl_clip.setText(trf("片段：{name}（无音频）", name=selected.label))
            self.table.setRowCount(0)
            self.table.setEnabled(False)
            self.sp_offset.setValue(0.0)
            self.sp_offset.setEnabled(False)
            for b in (self.b_del, self.b_reset, self.b_tap, self.b_auto):
                b.setEnabled(False)
            self.b_add.setEnabled(selected is not None)
        else:
            self.lbl_clip.setText(trf("片段：{name}（BPM/偏移只作用于这一段）",
                                      name=clip.label))
            tm = clip.timemap
            segs = tm.segments
            self.table.setEnabled(True)
            self.table.setRowCount(len(segs))
            for i, s in enumerate(segs):
                t_abs = clip.source_to_timeline(s.time_ms)
                it0 = QTableWidgetItem(f"{t_abs:.1f}")
                it0.setFlags(it0.flags() & ~Qt.ItemIsEditable if i == 0
                             else it0.flags() | Qt.ItemIsEditable)
                it1 = QTableWidgetItem(f"{s.bpm:g}")
                self.table.setItem(i, 0, it0)
                self.table.setItem(i, 1, it1)
            self.sp_offset.setEnabled(True)
            self.sp_offset.setValue(clip.source_to_timeline(tm.offset_ms))
            for b in (self.b_add, self.b_del, self.b_reset, self.b_tap, self.b_auto):
                b.setEnabled(True)
        rs = self.doc.project.render
        self.sp_offset_and_render(rs)
        self._loading = False

    def sp_offset_and_render(self, rs) -> None:
        i = self.cb_flow.findData(rs.flow)
        self.cb_flow.setCurrentIndex(max(0, i))
        self.sl_approach.setValue(rs.approach_s)
        self.sl_judge.setValue(rs.judge_ratio)
        self.sl_size.setValue(rs.note_size)
        self.sl_spread.setValue(rs.vspread)
        i = self.cb_ticks.findData(rs.ticks)
        self.cb_ticks.setCurrentIndex(max(0, i))
        i = self.cb_bg.findData(self.doc.project.export.background)
        self.cb_bg.setCurrentIndex(max(0, i))
        self.btn_bg.setColor(self.doc.project.export.bg_color)
        self.sl_post.setValue(getattr(rs, "post_speed", 1.0))
        self.sp_bar_w.setValue(int(rs.width))
        self.sp_bar_h.setValue(int(rs.height))
        self.sl_content.setValue(getattr(rs, "content_scale", 1.0))
        self.chk_snap.setChecked(self.doc.state.snap_on)
        j = self.cb_snap.findData(self.doc.state.snap_divisor)
        self.cb_snap.setCurrentIndex(max(0, j))

    # ---------------------------------------------------------------- 编辑
    def _on_cell(self, item: QTableWidgetItem) -> None:
        if self._loading:
            return
        clip = self._clip()
        if clip is None:
            self.refresh()
            return
        i, col = item.row(), item.column()
        segs = list(clip.timemap.segments)
        if not (0 <= i < len(segs)):
            return
        try:
            val = float(item.text())
        except ValueError:
            self.refresh()
            return
        before = self.doc.snapshot(include_clips=True)
        if col == 0:
            if i == 0:
                self.refresh()
                return
            src = clip.timeline_to_source(val)
            segs[i].time_ms = max(segs[i - 1].time_ms + 1.0, src)
        else:
            segs[i].bpm = max(1.0, min(1200.0, val))
        clip.timemap.set_segments(segs, clip.timemap.offset_ms)
        self.doc.commit_external("修改 BPM", before)
        self.refresh()
        self.changed.emit()

    def del_segment(self) -> None:
        clip = self._clip()
        if clip is None:
            return
        row = self.table.currentRow()
        if row <= 0:
            return
        before = self.doc.snapshot(include_clips=True)
        segs = list(clip.timemap.segments)
        if 0 <= row < len(segs) and len(segs) > 1:
            segs.pop(row)
        clip.timemap.set_segments(segs, clip.timemap.offset_ms)
        self.doc.commit_external("删除 BPM 段", before)
        self.refresh()
        self.changed.emit()

    def unify_bpm(self) -> None:
        from PySide6.QtWidgets import QInputDialog

        clip = self._clip()
        if clip is None:
            return
        cur = clip.timemap.segments[-1].bpm if clip.timemap.segments else 120.0
        bpm, ok = QInputDialog.getDouble(self, tr("统一 BPM"), tr("把这一段设为同一个 BPM："),
                                         cur, 1, 1200, 3)
        if not ok:
            return
        before = self.doc.snapshot(include_clips=True)
        off = clip.timemap.offset_ms
        clip.timemap.set_segments([BpmSegment(off, bpm)], off)
        self.doc.commit_external("统一 BPM", before)
        self.refresh()
        self.changed.emit()

    def snap(self, ms: float) -> float:
        clip = self._clip()
        st = self.doc.state
        if clip is None or not st.snap_on:
            return ms
        src = clip.timeline_to_source(ms)
        return clip.source_to_timeline(clip.timemap.snap(src, st.snap_divisor))

    def _apply_offset(self, v: float) -> None:
        if self._loading:
            return
        clip = self._clip()
        if clip is None:
            return
        src = clip.timeline_to_source(float(v))
        segs = list(clip.timemap.segments)
        clip.timemap.set_segments(segs, src)
        self.doc.touch("节拍偏移", "timing")
        self.changed.emit()

    def _apply_snap(self, *_) -> None:
        if self._loading:
            return
        self.doc.state.snap_on = self.chk_snap.isChecked()
        self.doc.state.snap_divisor = float(self.cb_snap.currentData())
        self.changed.emit()

    def _apply_bar_size(self, *_) -> None:
        """条带画布尺寸：同时把「导出尺寸」跟着改（两者原本一致时才跟随，避免覆盖用户自选）。"""
        if self._loading:
            return
        rs = self.doc.project.render
        ex = self.doc.project.export
        old_w, old_h = int(rs.width), int(rs.height)
        w, h = int(self.sp_bar_w.value()), int(self.sp_bar_h.value())
        follows = (int(ex.width), int(ex.height)) == (old_w, old_h)
        rs.width, rs.height = w, h
        if follows:
            ex.width, ex.height = w, h
        self.doc.touch("条带尺寸", "size")
        self.changed.emit()
        self.renderChanged.emit()

    def _apply_render(self, *_) -> None:
        if self._loading:
            return
        rs = self.doc.project.render
        rs.flow = self.cb_flow.currentData()
        rs.approach_s = self.sl_approach.value()
        rs.judge_ratio = self.sl_judge.value()
        rs.note_size = self.sl_size.value()
        rs.vspread = self.sl_spread.value()
        rs.ticks = self.cb_ticks.currentData()
        rs.post_speed = self.sl_post.value()
        rs.content_scale = self.sl_content.value()
        self.doc.project.export.background = self.cb_bg.currentData()
        self.doc.project.export.bg_color = self.btn_bg.color()
        self.doc.touch("节奏条参数")
        self.changed.emit()
        self.renderChanged.emit()
