"""外观面板。"""

from __future__ import annotations

import logging
import copy
import os
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
    QLabel, QListWidget, QPushButton, QVBoxLayout, QWidget, QMessageBox,
)
from ...doc import Doc
from ...i18n import tr, trf
from ... import segments as segments_io
from ...theme import PRESETS, SHAPE_LABELS, SHAPES, JudgeSegment, apply_preset
from ..dialogs import choose_skin_image
from ..widgets import FloatSlider, ColorButton, _skin_label, _scroll, _row


class StylePanel(QWidget):
    changed = Signal()
    seekRequested = Signal(float)
    saveStyleRequested = Signal()

    def __init__(self, doc: Doc, parent=None):
        super().__init__(parent)
        self.doc = doc
        self._loading = False
        inner = QWidget()
        root = QVBoxLayout(inner)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        boxp = QGroupBox("预设")
        fp = QVBoxLayout(boxp)
        self.cb_preset = QComboBox()
        self.cb_preset.addItem("选择预设…")
        for name in PRESETS:
            self.cb_preset.addItem(name)
        self.cb_preset.currentIndexChanged.connect(self._apply_preset)
        fp.addWidget(self.cb_preset)
        root.addWidget(boxp)

        pl = self.doc.project.theme.plate
        box1 = QGroupBox("底板")
        f1 = QFormLayout(box1)
        self.cb_plate = QComboBox()
        self.cb_plate.addItem("有底板", "plate")
        self.cb_plate.addItem("无底板", "none")
        self.cb_plate.currentIndexChanged.connect(self._apply)
        self.btn_plate = ColorButton(pl.color)
        self.btn_plate.colorChanged.connect(self._apply)
        self.sl_alpha = FloatSlider(0.0, 1.0, pl.alpha, 0.01, 2)
        self.sl_alpha.valueChanged.connect(self._apply)
        self.sl_top = FloatSlider(0.0, 0.6, pl.top_light, 0.01, 2)
        self.sl_top.valueChanged.connect(self._apply)
        self.sl_bot = FloatSlider(0.0, 0.8, pl.bottom_shade, 0.01, 2)
        self.sl_bot.valueChanged.connect(self._apply)
        self.sl_radius = FloatSlider(0.0, 0.5, pl.radius, 0.01, 2)
        self.sl_radius.valueChanged.connect(self._apply)
        self.sl_margin = FloatSlider(0.0, 0.3, pl.margin, 0.005, 3)
        self.sl_margin.valueChanged.connect(self._apply)
        self.sl_edge = FloatSlider(0.0, 0.6, pl.edge_line, 0.01, 2)
        self.sl_edge.valueChanged.connect(self._apply)
        self.sl_shadow = FloatSlider(0.0, 1.0, pl.shadow, 0.01, 2)
        self.sl_shadow.valueChanged.connect(self._apply)
        f1.addRow("模式", self.cb_plate)
        f1.addRow("颜色", self.btn_plate)
        f1.addRow("不透明度", self.sl_alpha)
        f1.addRow("顶部提亮", self.sl_top)
        f1.addRow("底部压暗", self.sl_bot)
        f1.addRow("圆角", self.sl_radius)
        f1.addRow("内缩", self.sl_margin)
        f1.addRow("边缘高光", self.sl_edge)
        f1.addRow("外阴影", self.sl_shadow)
        root.addWidget(box1)

        js = self.doc.project.theme.judge
        box2 = QGroupBox("判定点")
        f2 = QFormLayout(box2)
        self.cb_judge_mode = QComboBox()
        self.cb_judge_mode.addItem("菱形式", "diamond")
        self.cb_judge_mode.addItem("哑铃式", "dumbbell")
        self.cb_judge_mode.setToolTip(
            "哑铃式：上下两个圆点 + 竖杆 + 一根随 Beat 上下滑动的长条，"
            "到达最低点时正好是 Beat 命中判定区的瞬间")
        self.cb_judge_mode.currentIndexChanged.connect(self._apply)
        self.cb_judge_mode.currentIndexChanged.connect(self._apply_visibility)
        f2.addRow("判定点样式", self.cb_judge_mode)
        self.lbl_judge_credit = QLabel()
        self.lbl_judge_credit.setStyleSheet("color:#a1abb7; font-size:11px;")
        self.lbl_judge_credit.setTextFormat(Qt.RichText)
        self.lbl_judge_credit.setTextInteractionFlags(Qt.LinksAccessibleByMouse | Qt.LinksAccessibleByKeyboard)
        self.lbl_judge_credit.setOpenExternalLinks(True)
        self.lbl_judge_credit.setWordWrap(True)
        f2.addRow("", self.lbl_judge_credit)
        self.cb_judge_mode.currentIndexChanged.connect(self._update_judge_credit)
        self.chk_show_all = QCheckBox("显示全部选项")
        self.chk_show_all.setToolTip("关闭时只显示当前判定区样式相关的选项，避免误调无关参数")
        self.chk_show_all.toggled.connect(self._apply_visibility)
        f2.addRow("", self.chk_show_all)
        self.sl_jline = FloatSlider(0.0, 1.0, js.line_alpha, 0.01, 2)
        self.sl_jline.valueChanged.connect(self._apply)
        self.sl_jw = FloatSlider(0.0, 0.2, js.line_w, 0.005, 3)
        self.sl_jw.valueChanged.connect(self._apply)
        self.chk_idle = QCheckBox("判定点常驻")
        self.chk_idle.setToolTip("不管有没有音符，判定点上都常驻一枚标记；命中后按音符颜色闪一下")
        self.chk_idle.toggled.connect(self._apply)
        self.cb_judge_shape = QComboBox()
        for s in SHAPES:
            self.cb_judge_shape.addItem(SHAPE_LABELS[s], s)
        self.cb_judge_shape.currentIndexChanged.connect(self._apply)
        self.btn_judge_img = QPushButton("导入图像…")
        self.btn_judge_clear = QPushButton("恢复形状")
        self.lbl_judge_img = QLabel("未设置")
        self.lbl_judge_img.setStyleSheet("color:#8b949e;")
        self.btn_judge_img.clicked.connect(self._pick_judge_image)
        self.btn_judge_clear.clicked.connect(self._clear_judge_image)
        self.btn_idle = ColorButton(js.idle_color)
        self.btn_idle.colorChanged.connect(self._apply)
        self.sl_idle_scale = FloatSlider(0.4, 2.0, js.idle_scale, 0.01, 2)
        self.sl_idle_scale.valueChanged.connect(self._apply)
        self.chk_flash = QCheckBox("命中后按音符颜色闪一下")
        self.chk_flash.toggled.connect(self._apply)
        self.sl_tint = FloatSlider(0.0, 1.0, js.tint, 0.01, 2)
        self.sl_tint.valueChanged.connect(self._apply)
        self.sl_flash_ms = FloatSlider(40, 800, js.flash_ms, 10, 0, " ms")
        self.sl_flash_ms.valueChanged.connect(self._apply)
        self.sl_window = FloatSlider(10, 400, js.window_ms, 1, 0, " ms")
        self.sl_window.valueChanged.connect(self._apply)
        self.chk_pulse = QCheckBox("随 BPM 脉冲")
        self.chk_pulse.toggled.connect(self._apply)
        self.sl_pulse = FloatSlider(0.0, 1.0, js.pulse_strength, 0.01, 2)
        self.sl_pulse.valueChanged.connect(self._apply)
        self.chk_ring = QCheckBox("命中扩散圈")
        self.chk_ring.toggled.connect(self._apply)
        self.sl_glow = FloatSlider(0.0, 1.0, js.glow, 0.01, 2)
        self.sl_glow.valueChanged.connect(self._apply)
        self.sl_glow_r = FloatSlider(0.5, 5.0, getattr(js, "glow_radius", 1.85), 0.05, 2, "×")
        self.sl_glow_r.setToolTip("光晕半径 = 判定菱形半径 × 该倍率")
        self.sl_glow_r.valueChanged.connect(self._apply)
        self.sl_idle_alpha = FloatSlider(0.0, 1.0, getattr(js, "idle_alpha", 1.0), 0.01, 2)
        self.sl_idle_alpha.setToolTip("判定菱形整体透明度")
        self.sl_idle_alpha.valueChanged.connect(self._apply)
        self.sl_dia_ow = FloatSlider(0.0, 0.60, getattr(js, "dia_outline_w", 0.17), 0.01, 2)
        self.sl_dia_ow.setToolTip("判定菱形描边宽度（× 半径；0 = 无描边）")
        self.sl_dia_ow.valueChanged.connect(self._apply)
        self.chk_dia_oc_follow = QCheckBox("描边跟随音符色")
        self.chk_dia_oc_follow.toggled.connect(self._apply)
        self.btn_dia_oc = ColorButton(getattr(js, "dia_outline_color", "") or "#141a20")
        self.btn_dia_oc.colorChanged.connect(self._apply)
        self.sl_dia_oa = FloatSlider(0.0, 1.0, getattr(js, "dia_outline_alpha", 1.0), 0.01, 2)
        self.sl_dia_oa.valueChanged.connect(self._apply)
        self.chk_dia_below = QCheckBox("大菱形置于中轴线图层之下")
        self.chk_dia_below.setToolTip(
            "勾选后判定菱形画在横向中轴线之前，中轴线会盖在菱形上方；只在「菱形」判定区样式下生效")
        self.chk_dia_below.toggled.connect(self._apply)
        self.chk_mini = QCheckBox("显示小菱形")
        self.chk_mini.setToolTip("叠在判定菱形之上、音符之下的小菱形（无描边）")
        self.chk_mini.toggled.connect(self._apply)
        self.chk_dia_oc_follow.toggled.connect(
            lambda on: self.btn_dia_oc.setEnabled(not on))
        self.btn_mini = ColorButton(getattr(js, "mini_color", "#ffffff"))
        self.btn_mini.colorChanged.connect(self._apply)
        self.sl_mini_size = FloatSlider(0.0, 1.50, getattr(js, "mini_size", 0.45), 0.01, 2)
        self.sl_mini_size.setToolTip("相对判定菱形半径；0 = 不显示")
        self.sl_mini_size.valueChanged.connect(self._apply)
        self.sl_mini_alpha = FloatSlider(0.0, 1.0, getattr(js, "mini_alpha", 0.85), 0.01, 2)
        self.sl_mini_alpha.valueChanged.connect(self._apply)
        f2.addRow("竖线透明度", self.sl_jline)
        f2.addRow("竖线粗细", self.sl_jw)
        f2.addRow("", self.chk_idle)
        f2.addRow("形状", self.cb_judge_shape)
        f2.addRow("图像皮肤", _row(self.btn_judge_img, self.btn_judge_clear))
        f2.addRow("", self.lbl_judge_img)
        f2.addRow("标记颜色", self.btn_idle)
        f2.addRow("标记大小", self.sl_idle_scale)
        f2.addRow("", self.chk_flash)
        f2.addRow("染色强度", self.sl_tint)
        f2.addRow("染色时长", self.sl_flash_ms)
        f2.addRow("判定窗口", self.sl_window)
        f2.addRow("", self.chk_pulse)
        f2.addRow("脉冲强度", self.sl_pulse)
        f2.addRow("", self.chk_ring)
        f2.addRow("高亮光晕", self.sl_glow)
        f2.addRow("光晕半径", self.sl_glow_r)
        f2.addRow("标记透明度", self.sl_idle_alpha)
        f2.addRow("标记描边宽度", self.sl_dia_ow)
        f2.addRow("", _row(self.chk_dia_oc_follow, self.btn_dia_oc))
        f2.addRow("标记描边透明度", self.sl_dia_oa)
        f2.addRow("", self.chk_dia_below)
        f2.addRow("", _row(self.chk_mini, self.btn_mini))
        f2.addRow("小菱形大小", self.sl_mini_size)
        f2.addRow("小菱形透明度", self.sl_mini_alpha)
        root.addWidget(box2)

        box2b = QGroupBox("哑铃参数")
        f2b = QFormLayout(box2b)
        self.btn_dbcolor = ColorButton(str(getattr(js, "db_color", "#e9edf0") or "#e9edf0"))
        self.btn_dbcolor.setToolTip("哑铃本体的常驻颜色（命中时会按音符颜色短暂染色）")
        self.btn_dbcolor.colorChanged.connect(self._apply)
        f2b.addRow("哑铃颜色", self.btn_dbcolor)
        self.sl_db_circle = FloatSlider(0.015, 0.120,
                                        getattr(js, "db_circle_r", 0.040), 0.005, 3)
        self.sl_db_circle.setToolTip("两端圆点的常态半径（相对条高）；嫌小就调大")
        self.sl_db_circle.valueChanged.connect(self._apply)
        f2b.addRow("圆点常态大小", self.sl_db_circle)
        self.sl_db_len = FloatSlider(0.10, 0.45, getattr(js, "db_half_len", 0.31), 0.01, 2)
        self.sl_db_len.setToolTip("哑铃长度：中轴到上下圆点的距离（相对条高）；始终以 Beat 中轴上下对称")
        self.sl_db_gscale = FloatSlider(0.50, 2.00, getattr(js, "db_scale", 1.0), 0.05, 2)
        self.sl_db_gscale.setToolTip("哑铃整体大小：圆点、胶囊、杆宽、长度一起缩放")
        self.sl_db_dipa = FloatSlider(0.20, 1.20, getattr(js, "db_dip_a", 0.77), 0.01, 2)
        self.sl_db_dipa.setToolTip("动画 A（浅）：胶囊最低点 = 中轴往下多少倍半长；1.0 正好到下圆点")
        self.sl_db_dipb = FloatSlider(0.80, 2.20, getattr(js, "db_dip_b", 1.45), 0.01, 2)
        self.sl_db_dipb.setToolTip("动画 B（深）：胶囊最低点；>1 表示穿过下圆点")
        self.sl_db_dipc = FloatSlider(0.00, 1.00, getattr(js, "db_dip_c", 0.50), 0.01, 2)
        self.sl_db_dipc.setToolTip("动画 C（微）：只轻轻下压一点，命中时没有任何特效")
        self.sl_db_capw = FloatSlider(0.10, 0.50, getattr(js, "db_capsule_w", 0.26), 0.01, 2)
        self.sl_db_caph = FloatSlider(0.04, 0.24, getattr(js, "db_capsule_h", 0.10), 0.01, 2)
        self.sl_db_cappop = FloatSlider(1.00, 2.00, getattr(js, "db_cap_pop", 1.16), 0.01, 2)
        self.sl_db_cappop.setToolTip("命中到底部时胶囊自身的轻微膨胀倍率")
        self.sl_db_pop = FloatSlider(1.00, 3.00, getattr(js, "db_pop_scale", 1.65), 0.05, 2)
        self.sl_db_pop.setToolTip("动画 A：命中瞬间两侧圆点的膨胀倍率")
        self.sl_db_scale = FloatSlider(1.00, 1.60, getattr(js, "db_shake_scale", 1.12), 0.01, 2)
        self.sl_db_scale.setToolTip("动画 B：命中瞬间整体的放大倍率")
        self.sl_db_shake = FloatSlider(0.000, 0.080, getattr(js, "db_shake_amp", 0.025), 0.002, 3)
        self.sl_db_shake.setToolTip("动画 B：命中瞬间的抖动幅度（相对条高）")
        self.sl_db_rise = FloatSlider(0.30, 0.90, getattr(js, "db_rise_frac", 0.71), 0.01, 2)
        self.sl_db_rise.setToolTip("一个节拍内「上升」占的比例，剩下的是下落段")
        self.sl_db_gap = FloatSlider(0.30, 8.00, getattr(js, "db_idle_gap_ms", 1500.0) / 1000.0,
                                     0.1, 1, " s")
        self.sl_db_gap.setToolTip("距下一颗 Beat 超过这么久时，长条停止往复、静止在最高点")
        self.sl_db_in = FloatSlider(0.00, 3.00, getattr(js, "db_idle_in_ms", 900.0) / 1000.0, 0.05, 2, " s")
        self.sl_db_in.setToolTip("进入空闲：从最低点缓慢升回最高点的时间（想「慢慢升」就调大）")
        self.sl_db_out = FloatSlider(0.00, 3.00, getattr(js, "db_idle_out_ms", 300.0) / 1000.0, 0.05, 2, " s")
        self.sl_db_out.setToolTip("离开空闲：从最高点落向下一拍的时间（想「快速落下」就调小）")
        self.sl_db_cappopms = FloatSlider(0.10, 1.20, getattr(js, "db_cap_pop_ms", 280.0) / 1000.0, 0.02, 2, " s")
        self.sl_db_cappopms.setToolTip("胶囊膨胀的整段时长（命中前一半渐大、命中后一半渐小）")
        self.sl_db_top = FloatSlider(0.40, 1.20, getattr(js, "db_travel_top", 0.85), 0.01, 2)
        self.sl_db_top.setToolTip("胶囊常态最高点（也是空闲停留位置），相对半个哑铃长度")
        self.chk_db_topsplit = QCheckBox("分模式设置最高点")
        self.chk_db_topsplit.toggled.connect(self._apply)
        self.sl_db_topa = FloatSlider(0.40, 1.20, getattr(js, "db_top_a", 0.85), 0.01, 2)
        self.sl_db_topb = FloatSlider(0.40, 1.20, getattr(js, "db_top_b", 0.85), 0.01, 2)
        self.sl_db_topc = FloatSlider(0.40, 1.20, getattr(js, "db_top_c", 0.85), 0.01, 2)
        self.chk_db_topsplit.toggled.connect(self._sync_top_split)
        self.sl_db_popms = FloatSlider(0.10, 1.20, getattr(js, "db_pop_ms", 320.0) / 1000.0, 0.02, 2, " s")
        self.sl_db_popms.setToolTip("A：圆点膨胀的整段时长（命中前一半渐大、命中后一半渐小）")
        self.sl_db_shakems = FloatSlider(0.10, 1.20, getattr(js, "db_shake_ms", 320.0) / 1000.0, 0.02, 2, " s")
        self.sl_db_shakems.setToolTip("B：整体放大的整段时长（命中前一半渐大、命中后一半渐小）")
        self.sl_db_tintramp = FloatSlider(0.00, 0.60, getattr(js, "db_tint_ramp_ms", 140.0) / 1000.0, 0.01, 2, " s")
        self.sl_db_tintramp.setToolTip("命中前多久开始向该 Beat 的颜色渐变")
        self.chk_db_capsplit = QCheckBox("分模式设置胶囊膨胀")
        self.chk_db_capsplit.toggled.connect(self._apply)
        self.sl_db_capa = FloatSlider(1.00, 2.00, getattr(js, "db_cap_pop_a", 1.16), 0.01, 2, "×")
        self.sl_db_capb = FloatSlider(1.00, 2.00, getattr(js, "db_cap_pop_b", 1.16), 0.01, 2, "×")
        self.sl_db_capc = FloatSlider(1.00, 2.00, getattr(js, "db_cap_pop_c", 1.16), 0.01, 2, "×")
        self.chk_db_capsplit.toggled.connect(self._sync_cap_split)
        self.cb_db_ease = QComboBox()
        self.cb_db_ease.addItem("匀速", "none")
        self.cb_db_ease.addItem("仅最高点缓入缓出", "top")
        self.cb_db_ease.addItem("最高点+最低点都缓动", "both")
        self.cb_db_ease.setToolTip("胶囊在两端的速度曲线；最低点就是命中点")
        self.cb_db_ease.currentIndexChanged.connect(self._apply)
        self.sl_db_easestr = FloatSlider(0.0, 1.0, getattr(js, "db_ease_strength", 0.7), 0.01, 2)
        self.sl_db_easestr.setToolTip("缓入缓出的强度：0 = 等同于匀速，1 = 最明显的减速")
        self.sl_db_shakehz = FloatSlider(4.0, 60.0, getattr(js, "db_shake_hz", 30.0), 1.0, 1, " Hz")
        self.sl_db_shakehz.setToolTip("B：抖动的频率，越低越晃、越高越碎")
        self.sl_db_shakedur = FloatSlider(0.10, 2.00, getattr(js, "db_shake_dur_ms", 600.0) / 1000.0, 0.05, 2, " s")
        self.sl_db_shakedur.setToolTip("B：抖动持续多久（从命中开始衰减到 0）")
        self.btn_dboutline = ColorButton(str(getattr(js, "db_outline_color", "") or "#141a20"))
        self.btn_dboutline.setToolTip("哑铃与胶囊的描边颜色")
        self.btn_dboutline.colorChanged.connect(self._apply_db_outline)
        self.chk_dboutline_auto = QCheckBox("描边跟随音符色")
        self.chk_dboutline_auto.setToolTip("勾选时描边用各音符类型自己的描边色，忽略上面的颜色")
        self.chk_dboutline_auto.setChecked(not str(getattr(js, "db_outline_color", "") or ""))
        self.chk_dboutline_auto.toggled.connect(self._apply)
        self.sl_dboutw = FloatSlider(0.0, 3.0, getattr(js, "db_outline_w", 1.0), 0.05, 2, "×")
        self.sl_dboutw.setToolTip("描边宽度倍率，0 = 不描边")
        self.sl_dbouta = FloatSlider(0.0, 1.0, getattr(js, "db_outline_alpha", 1.0), 0.01, 2)
        self.sl_dbouta.setToolTip("描边透明度")
        for w in (self.sl_db_circle, self.sl_db_len, self.sl_db_gscale, self.sl_db_dipa,
                  self.sl_db_dipb, self.sl_db_dipc, self.sl_db_capw, self.sl_db_caph,
                  self.sl_db_cappop, self.sl_db_pop, self.sl_db_scale, self.sl_db_shake,
                  self.sl_db_rise, self.sl_db_gap, self.sl_db_in, self.sl_db_out,
                  self.sl_db_cappopms, self.sl_db_top, self.sl_db_topa,
                  self.sl_db_topb, self.sl_db_topc, self.sl_db_popms,
                  self.sl_db_shakems, self.sl_db_tintramp, self.sl_db_capa,
                  self.sl_db_capb, self.sl_db_capc, self.sl_db_easestr,
                  self.sl_db_shakehz, self.sl_db_shakedur, self.sl_dboutw,
                  self.sl_dbouta):
            w.valueChanged.connect(self._apply)
        f2b.addRow("哑铃长度", self.sl_db_len)
        f2b.addRow("哑铃整体大小", self.sl_db_gscale)
        f2b.addRow("A 浅下沉", self.sl_db_dipa)
        f2b.addRow("B 深下沉", self.sl_db_dipb)
        f2b.addRow("C 微下沉", self.sl_db_dipc)
        f2b.addRow("胶囊宽度/高度", _row(self.sl_db_capw, self.sl_db_caph))
        f2b.addRow("胶囊膨胀", self.sl_db_cappop)
        f2b.addRow("A 圆点膨胀", self.sl_db_pop)
        f2b.addRow("B 整体放大", self.sl_db_scale)
        f2b.addRow("B 抖动幅度", self.sl_db_shake)
        f2b.addRow("上升占比", self.sl_db_rise)
        f2b.addRow("空闲静止阈值", self.sl_db_gap)
        f2b.addRow("空闲：升回最高点", self.sl_db_in)
        f2b.addRow("空闲：落向下一拍", self.sl_db_out)
        f2b.addRow("胶囊膨胀时长", self.sl_db_cappopms)
        f2b.addRow("胶囊最高点", self.sl_db_top)
        f2b.addRow("", self.chk_db_topsplit)
        f2b.addRow("A/B/C 最高点", _row(self.sl_db_topa, self.sl_db_topb))
        f2b.addRow("", self.sl_db_topc)
        f2b.addRow("圆点膨胀时长", self.sl_db_popms)
        f2b.addRow("整体放大时长", self.sl_db_shakems)
        f2b.addRow("变色渐入", self.sl_db_tintramp)
        f2b.addRow("", self.chk_db_capsplit)
        f2b.addRow("A/B/C 胶囊膨胀", _row(self.sl_db_capa, self.sl_db_capb))
        f2b.addRow("", self.sl_db_capc)
        f2b.addRow("运动缓动", self.cb_db_ease)
        f2b.addRow("缓动强度", self.sl_db_easestr)
        f2b.addRow("抖动频率", self.sl_db_shakehz)
        f2b.addRow("抖动时长", self.sl_db_shakedur)
        f2b.addRow("描边颜色", _row(self.btn_dboutline, self.chk_dboutline_auto))
        f2b.addRow("描边宽度/透明度", _row(self.sl_dboutw, self.sl_dbouta))
        self.box_db = box2b
        root.addWidget(box2b)

        self._collect_mode_rows(f2)

        ax = self.doc.project.theme.axis
        box2c = QGroupBox("横向中轴线")
        f2c = QFormLayout(box2c)
        self.chk_ax = QCheckBox("显示轴线")
        self.chk_ax.setChecked(bool(getattr(ax, "enabled", True)))
        self.chk_ax.toggled.connect(self._apply)
        self.sl_axw = FloatSlider(0.000, 0.120, getattr(ax, "width", 0.012), 0.002, 3)
        self.sl_axw.setToolTip("线宽，相对条高")
        self.sl_axa = FloatSlider(0.0, 1.0, getattr(ax, "alpha", 0.20), 0.01, 2)
        self.btn_axc = ColorButton(str(getattr(ax, "color", "#ffffff")))
        self.btn_axc.colorChanged.connect(self._apply)
        self.sl_axow = FloatSlider(0.000, 0.060, getattr(ax, "outline_w", 0.0), 0.002, 3)
        self.sl_axow.setToolTip("描边宽度；0 = 不描边")
        self.sl_axoa = FloatSlider(0.0, 1.0, getattr(ax, "outline_alpha", 0.6), 0.01, 2)
        self.btn_axoc = ColorButton(str(getattr(ax, "outline_color", "#141a20")))
        self.btn_axoc.colorChanged.connect(self._apply)
        for w in (self.sl_axw, self.sl_axa, self.sl_axow, self.sl_axoa):
            w.valueChanged.connect(self._apply)
        f2c.addRow("", self.chk_ax)
        f2c.addRow("线宽/透明度", _row(self.sl_axw, self.sl_axa))
        f2c.addRow("线条颜色", self.btn_axc)
        f2c.addRow("描边宽度/透明度", _row(self.sl_axow, self.sl_axoa))
        f2c.addRow("描边颜色", self.btn_axoc)
        root.addWidget(box2c)

        box2d = QGroupBox("判定区分段")
        v2d = QVBoxLayout(box2d)
        self.list_seg = QListWidget()
        self.list_seg.setMaximumHeight(110)
        v2d.addWidget(self.list_seg)
        rowt = QHBoxLayout()
        self.sp_segtime = QDoubleSpinBox()
        self.sp_segtime.setRange(0.0, 36_000_000.0)
        self.sp_segtime.setDecimals(1)
        self.sp_segtime.setSingleStep(100.0)
        self.sp_segtime.setSuffix(" ms")
        self.sp_segtime.setToolTip("切分点的目标时间；可以直接输入或点「取播放头」")
        self.b_seg_now = QPushButton("取播放头")
        self.b_seg_jump = QPushButton("跳到选中段起点")
        rowt.addWidget(self.sp_segtime, 1)
        rowt.addWidget(self.b_seg_now)
        v2d.addLayout(rowt)
        rowb = QHBoxLayout()
        self.b_seg_split = QPushButton("在此时刻切分")
        self.b_seg_split.setToolTip("以左边输入的时间为界，把所在的段一分为二（两段先沿用同一套配置）")
        self.b_seg_del = QPushButton("删除选中段")
        rowb.addWidget(self.b_seg_split)
        rowb.addWidget(self.b_seg_del)
        v2d.addLayout(rowb)
        rowb2 = QHBoxLayout()
        self.b_seg_save = QPushButton("当前外观 → 选中段")
        self.b_seg_load = QPushButton("选中段 → 面板")
        self.b_seg_save.setToolTip("把下面这些判定区参数复制进选中的段落")
        self.b_seg_load.setToolTip("把选中段落的参数载入面板，方便继续编辑")
        rowb2.addWidget(self.b_seg_save)
        rowb2.addWidget(self.b_seg_load)
        rowb2.addWidget(self.b_seg_jump)
        v2d.addLayout(rowb2)
        rowf = QHBoxLayout()
        self.chk_fade = QCheckBox("段落间淡入淡出")
        self.sl_fadems = FloatSlider(0.10, 3.00, 0.40, 0.05, 2, " s")
        self.sl_fadems.setToolTip("整段过渡时长（边界前后各一半）")
        rowf.addWidget(self.chk_fade)
        rowf.addWidget(self.sl_fadems, 1)
        v2d.addLayout(rowf)
        self.cb_fadescope = QComboBox()
        self.cb_fadescope.addItem("淡入淡出作用：仅判定区", "judge")
        self.cb_fadescope.addItem("淡入淡出作用：判定区 + 横向轴线", "judge_axes")
        self.cb_fadescope.addItem("淡入淡出作用：判定区 + 轴线 + 音符", "all")
        v2d.addWidget(self.cb_fadescope)
        rowio = QHBoxLayout()
        self.b_seg_exp = QPushButton("导出分段配置…")
        self.b_seg_imp = QPushButton("读取分段配置…")
        rowio.addWidget(self.b_seg_exp)
        rowio.addWidget(self.b_seg_imp)
        v2d.addLayout(rowio)
        root.addWidget(box2d)
        # 把「判定区分段」提到表单最上面：选段/找时间不用滚到底
        root.removeWidget(box2d)
        root.insertWidget(1, box2d)
        self.box_seg = box2d

        gs = self.doc.project.theme.ghost
        box3 = QGroupBox("命中后残影")
        f3 = QFormLayout(box3)
        self.cb_ghost = QComboBox()
        self.cb_ghost.addItem("灰块", "square")
        self.cb_ghost.addItem("原样式淡出", "fade")
        self.cb_ghost.addItem("不显示", "off")
        self.cb_ghost.currentIndexChanged.connect(self._apply)
        self.cb_gshape = QComboBox()
        for s in SHAPES:
            self.cb_gshape.addItem(SHAPE_LABELS[s], s)
        self.cb_gshape.currentIndexChanged.connect(self._apply)
        self.btn_gcolor = ColorButton(gs.color)
        self.btn_gcolor.colorChanged.connect(self._apply)
        self.btn_goutline = ColorButton(gs.outline)
        self.btn_goutline.colorChanged.connect(self._apply)
        self.sl_galpha = FloatSlider(0.0, 1.0, gs.alpha, 0.01, 2)
        self.sl_galpha.valueChanged.connect(self._apply)
        self.sl_gsize = FloatSlider(0.2, 1.5, gs.size, 0.01, 2)
        self.sl_gsize.valueChanged.connect(self._apply)
        self.sl_gdelay = FloatSlider(0.0, 1000.0, gs.delay_ms, 10, 0, " ms")
        self.sl_gdelay.setToolTip("命中后延迟多久开始变形（0 = 命中瞬间开始）")
        self.sl_gdelay.valueChanged.connect(self._apply)
        self.sl_gmorph = FloatSlider(0.0, 800.0, gs.morph_ms, 10, 0, " ms")
        self.sl_gmorph.setToolTip("从原音符旋转 90° 并渐变成灰块所需时间；0 = 瞬间切换")
        self.sl_gmorph.valueChanged.connect(self._apply)
        self.sl_gfade = FloatSlider(0.0, 3.0, gs.fade_s, 0.01, 2, " s")
        self.sl_gfade.valueChanged.connect(self._apply)
        self.sl_goow = FloatSlider(0.0, 3.0, getattr(gs, "outline_w", 1.0), 0.05, 2, "×")
        self.sl_goow.setToolTip("灰块描边宽度 = 音符描边宽度 × 该倍率（0 = 无描边）")
        self.sl_goow.valueChanged.connect(self._apply)
        f3.addRow("模式", self.cb_ghost)
        f3.addRow("形状", self.cb_gshape)
        f3.addRow("颜色", self.btn_gcolor)
        f3.addRow("不透明度", self.sl_galpha)
        f3.addRow("大小", self.sl_gsize)
        f3.addRow("延迟", self.sl_gdelay)
        f3.addRow("过渡时长", self.sl_gmorph)
        f3.addRow("消失时长", self.sl_gfade)
        f3.addRow("描边色", self.btn_goutline)
        f3.addRow("描边宽度", self.sl_goow)
        root.addWidget(box3)
        root.addStretch(1)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.time_provider = None          # 由主窗口注入：返回当前播放位置(ms)
        self.b_seg_split.clicked.connect(self.seg_split)
        self.b_seg_now.clicked.connect(self.seg_take_playhead)
        self.b_seg_jump.clicked.connect(self.seg_seek_start)
        self.b_seg_del.clicked.connect(self.seg_delete)
        self.b_seg_save.clicked.connect(self.seg_capture)
        self.b_seg_load.clicked.connect(self.seg_to_panel)
        self.b_seg_exp.clicked.connect(self.seg_export)
        self.b_seg_imp.clicked.connect(self.seg_import)
        self.chk_fade.toggled.connect(self._apply)
        self.sl_fadems.valueChanged.connect(self._apply)
        self.cb_fadescope.currentIndexChanged.connect(self._apply)
        btn_save_style = QPushButton("保存音符与判定样式包…")
        btn_save_style.setToolTip("保存音符种类和判定点设置，稍后从文件菜单导入。")
        btn_save_style.clicked.connect(self.saveStyleRequested.emit)
        lay.addWidget(_scroll(inner))
        lay.addWidget(btn_save_style)
        self.refresh()

    def refresh(self) -> None:
        self._loading = True
        th = self.doc.project.theme
        pl, js, gs = th.plate, th.judge, th.ghost
        self.cb_plate.setCurrentIndex(0 if pl.mode == "plate" else 1)
        self.btn_plate.setColor(pl.color)
        self.sl_alpha.setValue(pl.alpha)
        self.sl_top.setValue(pl.top_light)
        self.sl_bot.setValue(pl.bottom_shade)
        self.sl_radius.setValue(pl.radius)
        self.sl_margin.setValue(pl.margin)
        self.sl_edge.setValue(pl.edge_line)
        self.sl_shadow.setValue(pl.shadow)
        self.sl_jline.setValue(js.line_alpha)
        self.sl_jw.setValue(js.line_w)
        self.chk_idle.setChecked(bool(js.idle))
        i = self.cb_judge_mode.findData(str(getattr(js, "mode", "diamond")))
        self.cb_judge_mode.setCurrentIndex(max(0, i))
        self._update_judge_credit()
        self.btn_dbcolor.setColor(str(getattr(js, "db_color", "#e9edf0") or "#e9edf0"))
        self.sl_db_circle.setValue(getattr(js, "db_circle_r", 0.040))
        self.sl_db_len.setValue(getattr(js, "db_half_len", 0.31))
        self.sl_db_gscale.setValue(getattr(js, "db_scale", 1.0))
        self.sl_db_dipa.setValue(getattr(js, "db_dip_a", 0.77))
        self.sl_db_dipb.setValue(getattr(js, "db_dip_b", 1.45))
        self.sl_db_dipc.setValue(getattr(js, "db_dip_c", 0.50))
        self.sl_db_capw.setValue(getattr(js, "db_capsule_w", 0.26))
        self.sl_db_caph.setValue(getattr(js, "db_capsule_h", 0.10))
        self.sl_db_cappop.setValue(getattr(js, "db_cap_pop", 1.16))
        self.sl_db_pop.setValue(getattr(js, "db_pop_scale", 1.65))
        self.sl_db_scale.setValue(getattr(js, "db_shake_scale", 1.12))
        self.sl_db_shake.setValue(getattr(js, "db_shake_amp", 0.025))
        self.sl_db_rise.setValue(getattr(js, "db_rise_frac", 0.71))
        self.sl_db_gap.setValue(getattr(js, "db_idle_gap_ms", 1500.0) / 1000.0)
        self.sl_db_in.setValue(getattr(js, "db_idle_in_ms", 900.0) / 1000.0)
        self.sl_db_out.setValue(getattr(js, "db_idle_out_ms", 300.0) / 1000.0)
        self.sl_db_cappopms.setValue(getattr(js, "db_cap_pop_ms", 280.0) / 1000.0)
        self.sl_db_top.setValue(getattr(js, "db_travel_top", 0.85))
        self.chk_db_topsplit.setChecked(bool(getattr(js, "db_top_split", False)))
        self.sl_db_topa.setValue(getattr(js, "db_top_a", 0.85))
        self.sl_db_topb.setValue(getattr(js, "db_top_b", 0.85))
        self.sl_db_topc.setValue(getattr(js, "db_top_c", 0.85))
        self.sl_db_popms.setValue(getattr(js, "db_pop_ms", 320.0) / 1000.0)
        self.sl_db_shakems.setValue(getattr(js, "db_shake_ms", 320.0) / 1000.0)
        self.sl_db_tintramp.setValue(getattr(js, "db_tint_ramp_ms", 140.0) / 1000.0)
        self.chk_db_capsplit.setChecked(bool(getattr(js, "db_cap_pop_split", False)))
        self.sl_db_capa.setValue(getattr(js, "db_cap_pop_a", 1.16))
        self.sl_db_capb.setValue(getattr(js, "db_cap_pop_b", 1.16))
        self.sl_db_capc.setValue(getattr(js, "db_cap_pop_c", 1.16))
        i = self.cb_db_ease.findData(str(getattr(js, "db_ease_mode", "both")))
        self.cb_db_ease.setCurrentIndex(max(0, i))
        self.sl_db_easestr.setValue(getattr(js, "db_ease_strength", 0.7))
        self.sl_db_shakehz.setValue(getattr(js, "db_shake_hz", 30.0))
        self.sl_db_shakedur.setValue(getattr(js, "db_shake_dur_ms", 600.0) / 1000.0)
        self.btn_dboutline.setColor(str(getattr(js, "db_outline_color", "") or "#141a20"))
        self.chk_dboutline_auto.setChecked(not str(getattr(js, "db_outline_color", "") or ""))
        self.sl_dboutw.setValue(getattr(js, "db_outline_w", 1.0))
        self.sl_dbouta.setValue(getattr(js, "db_outline_alpha", 1.0))
        self.chk_ax.setChecked(bool(getattr(self.doc.project.theme.axis, "enabled", True)))
        self.sl_axw.setValue(getattr(self.doc.project.theme.axis, "width", 0.012))
        self.sl_axa.setValue(getattr(self.doc.project.theme.axis, "alpha", 0.20))
        self.btn_axc.setColor(str(getattr(self.doc.project.theme.axis, "color", "#ffffff")))
        self.sl_axow.setValue(getattr(self.doc.project.theme.axis, "outline_w", 0.0))
        self.sl_axoa.setValue(getattr(self.doc.project.theme.axis, "outline_alpha", 0.6))
        self.btn_axoc.setColor(str(getattr(self.doc.project.theme.axis, "outline_color", "#141a20")))
        th = self.doc.project.theme
        fd = th.fade
        self.chk_fade.setChecked(bool(getattr(fd, "enabled", True)))
        self.sl_fadems.setValue(float(getattr(fd, "ms", 400.0)) / 1000.0)
        i = self.cb_fadescope.findData(str(getattr(fd, "scope", "judge")))
        self.cb_fadescope.setCurrentIndex(max(0, i))
        self._refresh_segments()
        self._sync_cap_split()
        self._sync_top_split()
        i = self.cb_judge_shape.findData(js.shape)
        self.cb_judge_shape.setCurrentIndex(max(0, i))
        self.lbl_judge_img.setText(_skin_label(js.image))
        self.btn_idle.setColor(js.idle_color)
        self.sl_idle_scale.setValue(js.idle_scale)
        self.sl_glow_r.setValue(getattr(js, "glow_radius", 1.85))
        self.sl_idle_alpha.setValue(getattr(js, "idle_alpha", 1.0))
        self.sl_dia_ow.setValue(getattr(js, "dia_outline_w", 0.17))
        self.chk_dia_oc_follow.setChecked(not getattr(js, "dia_outline_color", ""))
        self.btn_dia_oc.setColor(getattr(js, "dia_outline_color", "") or "#141a20")
        self.btn_dia_oc.setEnabled(bool(getattr(js, "dia_outline_color", "")))
        self.sl_dia_oa.setValue(getattr(js, "dia_outline_alpha", 1.0))
        self.chk_dia_below.setChecked(bool(getattr(js, "dia_below", False)))
        self.chk_mini.setChecked(bool(getattr(js, "mini", False)))
        self.btn_mini.setColor(getattr(js, "mini_color", "#ffffff"))
        self.sl_mini_size.setValue(getattr(js, "mini_size", 0.45))
        self.sl_mini_alpha.setValue(getattr(js, "mini_alpha", 0.85))
        self.chk_flash.setChecked(js.flash)
        self.sl_tint.setValue(js.tint)
        self.sl_flash_ms.setValue(js.flash_ms)
        self.sl_window.setValue(js.window_ms)
        self.chk_pulse.setChecked(js.pulse)
        self.sl_pulse.setValue(js.pulse_strength)
        self.chk_ring.setChecked(js.ring)
        self.sl_glow.setValue(js.glow)
        i = self.cb_ghost.findData(gs.mode)
        self.cb_ghost.setCurrentIndex(max(0, i))
        i = self.cb_gshape.findData(gs.shape)
        self.cb_gshape.setCurrentIndex(max(0, i))
        self.btn_gcolor.setColor(gs.color)
        self.btn_goutline.setColor(gs.outline)
        self.sl_galpha.setValue(gs.alpha)
        self.sl_gsize.setValue(gs.size)
        self.sl_gdelay.setValue(gs.delay_ms)
        self.sl_gmorph.setValue(gs.morph_ms)
        self.sl_gfade.setValue(gs.fade_s)
        self.sl_goow.setValue(getattr(gs, "outline_w", 1.0))
        self._loading = False

    def _apply_preset(self, idx: int) -> None:
        if self._loading or idx <= 0:
            return
        apply_preset(self.doc.project.theme, self.cb_preset.itemText(idx))
        self.refresh()
        self.doc.touch("应用预设")
        self.changed.emit()

    def _sync_top_split(self) -> None:
        """勾了「分模式设置最高点」才允许单独调 A/B/C 的最高点。"""
        on = self.chk_db_topsplit.isChecked()
        for w in (self.sl_db_topa, self.sl_db_topb, self.sl_db_topc):
            w.setEnabled(on)

    # ------------------------------------------------------------ 判定区分段
    @staticmethod
    def _fmt_ms(ms: float) -> str:
        ms = max(0.0, float(ms))
        return f"{int(ms // 60000):02d}:{(ms % 60000) / 1000:06.3f}"

    def _refresh_segments(self) -> None:
        segs = self.doc.project.theme.segments
        row = self.list_seg.currentRow()
        self.list_seg.blockSignals(True)
        self.list_seg.clear()
        for s in segs:
            end = "结尾" if float(s.end_ms) <= float(s.start_ms) else self._fmt_ms(s.end_ms)
            mode = "哑铃" if str(getattr(s.style, "mode", "diamond")) == "dumbbell" else "菱形"
            self.list_seg.addItem(f"{self._fmt_ms(s.start_ms)} → {end}    [{mode}]")
        self.list_seg.blockSignals(False)
        if 0 <= row < len(segs):
            self.list_seg.setCurrentRow(row)

    def _seg_time(self) -> float:
        try:
            return float(self.time_provider()) if self.time_provider else 0.0
        except Exception:
            return 0.0

    def seg_take_playhead(self) -> None:
        self.sp_segtime.setValue(max(0.0, self._seg_time()))

    def seg_seek_start(self) -> None:
        row = self.list_seg.currentRow()
        segs = self.doc.project.theme.segments
        if 0 <= row < len(segs):
            self.seekRequested.emit(float(segs[row].start_ms))

    def seg_split(self) -> None:
        t = float(self.sp_segtime.value())
        th = self.doc.project.theme
        segs = sorted(map(copy.copy, th.segments), key=lambda s: float(s.start_ms))
        if not segs:
            segs = [JudgeSegment(0.0, t, copy.deepcopy(th.judge)),
                    JudgeSegment(t, 0.0, copy.deepcopy(th.judge))]
        else:
            hit = None
            for s in segs:
                st, en = float(s.start_ms), float(s.end_ms)
                if t >= st and (en <= st or t < en):
                    hit = s
                    break
            if hit is None:
                segs.append(JudgeSegment(t, 0.0, copy.deepcopy(th.judge)))
            elif t > float(hit.start_ms) + 1.0:
                old_end = float(hit.end_ms)
                hit.end_ms = t
                segs.append(JudgeSegment(t, old_end, copy.deepcopy(hit.style)))
        new_segments = sorted(segs, key=lambda s: float(s.start_ms))

        def apply() -> None:
            th.segments = new_segments

        self.doc.edit("切分判定区分段", apply, include_theme=True)
        self._refresh_segments()
        self.changed.emit()

    def seg_delete(self) -> None:
        row = self.list_seg.currentRow()
        segs = self.doc.project.theme.segments
        if not (0 <= row < len(segs)):
            return
        self.doc.edit("删除判定区分段", lambda: segs.pop(row), include_theme=True)
        self._refresh_segments()
        self.changed.emit()

    def seg_capture(self) -> None:
        row = self.list_seg.currentRow()
        segs = self.doc.project.theme.segments
        if not (0 <= row < len(segs)):
            QMessageBox.information(self, tr("先选一段"), tr("请先在列表里选中要写入的段落。"))
            return
        style = copy.deepcopy(self.doc.project.theme.judge)
        self.doc.edit("写入判定区分段", lambda: setattr(segs[row], "style", style),
                      include_theme=True)
        self._refresh_segments()
        self.changed.emit()

    def seg_to_panel(self) -> None:
        row = self.list_seg.currentRow()
        segs = self.doc.project.theme.segments
        if not (0 <= row < len(segs)):
            return
        style = copy.deepcopy(segs[row].style)
        self.doc.edit("载入判定区分段", lambda: setattr(self.doc.project.theme, "judge", style),
                      include_theme=True)
        self.refresh()
        self.changed.emit()

    def seg_export(self) -> None:
        base = os.path.dirname(self.doc.project.path) if self.doc.project.path else os.getcwd()
        path, _ = QFileDialog.getSaveFileName(
            self, tr("导出分段配置"), os.path.join(base, "judge_segments.json"),
            "JSON (*.json)")
        if not path:
            return
        try:
            saved = segments_io.save(self.doc.project.theme, path)
        except Exception as e:  # noqa: BLE001
            logging.error("分段导出失败 %s：%s", path, e)
            QMessageBox.warning(self, tr("导出失败"), str(e))
            return
        self.statusTip()
        QMessageBox.information(self, tr("已导出"), saved)

    def seg_import(self) -> None:
        base = os.path.dirname(self.doc.project.path) if self.doc.project.path else os.getcwd()
        path, _ = QFileDialog.getOpenFileName(
            self, tr("读取分段配置"), base, "JSON (*.json)")
        if not path:
            return
        holder: dict = {}
        try:
            def apply() -> None:
                holder["n"] = segments_io.load(self.doc.project.theme, path)

            self.doc.edit("读取判定区分段", apply, include_theme=True)
            n = int(holder.get("n", 0))
        except Exception as e:  # noqa: BLE001
            logging.error("分段读取失败 %s：%s", path, e)
            QMessageBox.warning(self, tr("读取失败"), str(e))
            return
        self.refresh()
        self.changed.emit()
        QMessageBox.information(self, tr("已读取"), trf("读入 {n} 个判定区分段", n=n))

    # ------------------------------------------------- 判定区选项按样式过滤
    def _collect_mode_rows(self, form) -> None:
        """把「只跟菱形有关」的行记录下来，切换样式时隐藏/显示。"""
        diamond_widgets = [
            self.chk_idle, self.cb_judge_shape, self.btn_judge_img, self.btn_judge_clear, self.lbl_judge_img,
            self.btn_idle, self.sl_idle_scale, self.sl_idle_alpha,
            self.sl_dia_ow, self.btn_dia_oc, self.chk_dia_oc_follow, self.sl_dia_oa,
            self.chk_dia_below, self.chk_mini, self.btn_mini,
            self.sl_mini_size, self.sl_mini_alpha,
            self.chk_pulse, self.sl_pulse, self.chk_ring, self.sl_glow, self.sl_glow_r,
            self.sl_jline, self.sl_jw,
        ]
        diamond_ids = {id(w) for w in diamond_widgets}
        self._diamond_rows = []
        for i in range(form.rowCount()):
            field = form.itemAt(i, QFormLayout.FieldRole)
            label = form.itemAt(i, QFormLayout.LabelRole)
            fw = field.widget() if field is not None else None
            if fw is None:
                continue
            hit = id(fw) in diamond_ids
            if not hit:
                # 组合行：字段是一个容器，看它内部有没有菱形控件
                for w in diamond_widgets:
                    try:
                        if fw.isAncestorOf(w):
                            hit = True
                            break
                    except Exception as exc:
                        logging.debug("判定区控件已销毁：%s", exc)
            if hit:
                lw = label.widget() if label is not None else None
                self._diamond_rows.append((lw, fw))
        self._apply_visibility()

    def _update_judge_credit(self) -> None:
        def link(name: str, url: str) -> str:
            return f'<a href="{url}" style="color:#83c5ff">{name}</a>'

        if self.cb_judge_mode.currentData() == "dumbbell":
            authors = link("Fesutora", "https://www.iwara.tv/profile/fesutora")
        else:
            authors = trf("{first}、{second}", first=link("Lesmaker", "https://x.com/lesmakerfh"),
                          second=link("PixelFH", "https://x.com/FhPixel"))
        self.lbl_judge_credit.setText(trf("该样式参考 {authors}", authors=authors))

    def _apply_visibility(self, *_) -> None:
        """只显示当前样式相关的选项；勾了「显示全部」就全显示。"""
        rows = getattr(self, "_diamond_rows", None)
        if not rows:
            return
        show_all = self.chk_show_all.isChecked()
        is_diamond = str(self.cb_judge_mode.currentData() or "diamond") == "diamond"
        for lw, fw in rows:
            vis = show_all or is_diamond
            if lw is not None:
                lw.setVisible(vis)
            fw.setVisible(vis)
        box_db = getattr(self, "box_db", None)
        if box_db is not None:
            box_db.setVisible(show_all or not is_diamond)

    def _apply_db_outline(self) -> None:
        if self.chk_dboutline_auto.isChecked():
            self.chk_dboutline_auto.setChecked(False)
        else:
            self._apply()

    def _sync_cap_split(self) -> None:
        """勾了「分模式设置胶囊膨胀」才允许单独调 A/B/C 的膨胀倍率。"""
        on = self.chk_db_capsplit.isChecked()
        for w in (self.sl_db_capa, self.sl_db_capb, self.sl_db_capc):
            w.setEnabled(on)

    def _pick_judge_image(self) -> None:
        path = choose_skin_image(self)
        if not path:
            return
        self.doc.project.theme.judge.image = path
        self._load_style()
        self.doc.touch("外观")
        self.changed.emit()

    def _clear_judge_image(self) -> None:
        self.doc.project.theme.judge.image = ""
        self._load_style()
        self.doc.touch("外观")
        self.changed.emit()

    def _apply(self, *_) -> None:
        if self._loading:
            return
        th = self.doc.project.theme
        pl, js, gs = th.plate, th.judge, th.ghost
        pl.mode = self.cb_plate.currentData()
        pl.color = self.btn_plate.color()
        pl.alpha = self.sl_alpha.value()
        pl.top_light = self.sl_top.value()
        pl.bottom_shade = self.sl_bot.value()
        pl.radius = self.sl_radius.value()
        pl.margin = self.sl_margin.value()
        pl.edge_line = self.sl_edge.value()
        pl.shadow = self.sl_shadow.value()
        js.line_alpha = self.sl_jline.value()
        js.line_w = self.sl_jw.value()
        js.idle = self.chk_idle.isChecked()
        js.mode = self.cb_judge_mode.currentData()
        js.db_color = self.btn_dbcolor.color()
        js.db_circle_r = self.sl_db_circle.value()
        js.db_half_len = self.sl_db_len.value()
        js.db_scale = self.sl_db_gscale.value()
        js.db_dip_a = self.sl_db_dipa.value()
        js.db_dip_b = self.sl_db_dipb.value()
        js.db_dip_c = self.sl_db_dipc.value()
        js.db_capsule_w = self.sl_db_capw.value()
        js.db_capsule_h = self.sl_db_caph.value()
        js.db_cap_pop = self.sl_db_cappop.value()
        js.db_pop_scale = self.sl_db_pop.value()
        js.db_shake_scale = self.sl_db_scale.value()
        js.db_shake_amp = self.sl_db_shake.value()
        js.db_rise_frac = self.sl_db_rise.value()
        js.db_idle_gap_ms = self.sl_db_gap.value() * 1000.0
        js.db_idle_in_ms = self.sl_db_in.value() * 1000.0
        js.db_idle_out_ms = self.sl_db_out.value() * 1000.0
        js.db_idle_glide_ms = js.db_idle_out_ms   # 旧字段同步，兼容旧版读取
        js.db_cap_pop_ms = self.sl_db_cappopms.value() * 1000.0
        js.db_travel_top = self.sl_db_top.value()
        js.db_top_split = self.chk_db_topsplit.isChecked()
        js.db_top_a = self.sl_db_topa.value()
        js.db_top_b = self.sl_db_topb.value()
        js.db_top_c = self.sl_db_topc.value()
        js.db_pop_ms = self.sl_db_popms.value() * 1000.0
        js.db_shake_ms = self.sl_db_shakems.value() * 1000.0
        js.db_tint_ramp_ms = self.sl_db_tintramp.value() * 1000.0
        js.db_cap_pop_split = self.chk_db_capsplit.isChecked()
        js.db_cap_pop_a = self.sl_db_capa.value()
        js.db_cap_pop_b = self.sl_db_capb.value()
        js.db_cap_pop_c = self.sl_db_capc.value()
        js.db_ease_mode = self.cb_db_ease.currentData()
        js.db_ease_strength = self.sl_db_easestr.value()
        js.db_shake_hz = self.sl_db_shakehz.value()
        js.db_shake_dur_ms = self.sl_db_shakedur.value() * 1000.0
        js.db_outline_color = ("" if self.chk_dboutline_auto.isChecked()
                               else self.btn_dboutline.color())
        js.db_outline_w = self.sl_dboutw.value()
        js.db_outline_alpha = self.sl_dbouta.value()
        ax = self.doc.project.theme.axis
        ax.enabled = self.chk_ax.isChecked()
        ax.width = self.sl_axw.value()
        ax.alpha = self.sl_axa.value()
        ax.color = self.btn_axc.color()
        ax.outline_w = self.sl_axow.value()
        ax.outline_alpha = self.sl_axoa.value()
        ax.outline_color = self.btn_axoc.color()
        fd = self.doc.project.theme.fade
        fd.enabled = self.chk_fade.isChecked()
        fd.ms = self.sl_fadems.value() * 1000.0
        fd.scope = self.cb_fadescope.currentData()
        row = self.list_seg.currentRow()
        segs = self.doc.project.theme.segments
        if 0 <= row < len(segs):
            segs[row].style = copy.deepcopy(js)
        js.shape = self.cb_judge_shape.currentData()
        js.idle_color = self.btn_idle.color()
        js.idle_scale = self.sl_idle_scale.value()
        js.glow_radius = self.sl_glow_r.value()
        js.idle_alpha = self.sl_idle_alpha.value()
        js.dia_outline_w = self.sl_dia_ow.value()
        js.dia_outline_color = "" if self.chk_dia_oc_follow.isChecked() else self.btn_dia_oc.color()
        js.dia_outline_alpha = self.sl_dia_oa.value()
        js.dia_below = self.chk_dia_below.isChecked()
        js.mini = self.chk_mini.isChecked()
        js.mini_color = self.btn_mini.color()
        js.mini_size = self.sl_mini_size.value()
        js.mini_alpha = self.sl_mini_alpha.value()
        js.tint = self.sl_tint.value()
        js.flash_ms = self.sl_flash_ms.value()
        js.flash = self.chk_flash.isChecked()
        js.window_ms = self.sl_window.value()
        js.pulse = self.chk_pulse.isChecked()
        js.pulse_strength = self.sl_pulse.value()
        js.ring = self.chk_ring.isChecked()
        js.glow = self.sl_glow.value()
        gs.mode = self.cb_ghost.currentData()
        gs.outline_w = self.sl_goow.value()
        gs.shape = self.cb_gshape.currentData()
        gs.color = self.btn_gcolor.color()
        gs.outline = self.btn_goutline.color()
        gs.alpha = self.sl_galpha.value()
        gs.size = self.sl_gsize.value()
        gs.delay_ms = self.sl_gdelay.value()
        gs.morph_ms = self.sl_gmorph.value()
        gs.fade_s = self.sl_gfade.value()
        self.doc.touch("外观")
        self.changed.emit()
