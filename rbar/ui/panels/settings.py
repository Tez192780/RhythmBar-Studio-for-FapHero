"""设置面板。"""

from __future__ import annotations

import os
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QLabel,
    QLineEdit, QPushButton, QVBoxLayout, QWidget,
)
from ...audio import FFMPEG_NAME, find_ffmpeg
from ...doc import Doc
from ...i18n import tr, trf
from ..widgets import FloatSlider, _scroll, _row


class SettingsPanel(QWidget):
    """应用级设置（不改工程数据）。"""

    changed = Signal()
    customizeRequested = Signal()

    def __init__(self, doc: Doc, settings, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.settings = settings
        self._loading = False
        inner = QWidget()
        root = QVBoxLayout(inner)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        box = QGroupBox("音频 / 播放")
        f = QFormLayout(box)
        self.ed_ffmpeg = QLineEdit()
        self.ed_ffmpeg.editingFinished.connect(self._apply)
        b = QPushButton("…")
        b.setFixedWidth(30)
        b.clicked.connect(self._browse_ffmpeg)
        f.addRow("ffmpeg", _row(self.ed_ffmpeg, b))
        self.sl_latency = FloatSlider(-300, 300, 0, 1, 0, " ms")
        self.sl_latency.setToolTip("当前时间和声音对不齐时在这校准：画面比声音慢就调小")
        self.sl_latency.valueChanged.connect(self._apply)
        f.addRow("音画延迟校准", self.sl_latency)
        self.sl_volume = FloatSlider(0.0, 1.0, 0.85, 0.01, 2)
        self.sl_volume.valueChanged.connect(self._apply)
        f.addRow("音量", self.sl_volume)
        self.cb_rate = QComboBox()
        for r in (0.5, 0.75, 1.0, 1.25, 1.5):
            self.cb_rate.addItem(f"{r:g}×", r)
        self.cb_rate.currentIndexChanged.connect(self._apply)
        f.addRow("试听速度", self.cb_rate)
        self.sp_tap = QDoubleSpinBox()
        self.sp_tap.setRange(30, 1000)
        self.sp_tap.setSuffix(" ms")
        self.sp_tap.setToolTip("打点时两次点击小于这个间隔就忽略")
        self.sp_tap.valueChanged.connect(self._apply)
        f.addRow("打点最小间隔", self.sp_tap)
        self.chk_safe = QCheckBox("预览显示安全框和尺寸标注")
        self.chk_safe.toggled.connect(self._apply)
        f.addRow("", self.chk_safe)
        self.chk_updates = QCheckBox("启动时检查更新")
        self.chk_updates.setToolTip(
            "启动约 2.5 秒后查一次 GitHub Release；成功后 6 小时内不重复，失败会稍后重试")
        self.chk_updates.toggled.connect(self._apply)
        f.addRow("", self.chk_updates)
        hint = QLabel("音量、试听速度和安全框仅本次有效，重启后恢复默认值。")
        hint.setWordWrap(True)
        f.addRow(hint)
        root.addWidget(box)

        box2 = QGroupBox("快捷键（部分）")
        v = QVBoxLayout(box2)
        lbl = QLabel(
            "V / B / R / Tab 切换「选择拖拽 / 放置音符 / 框选区间」三种鼠标模式\n"
            "放置模式：单击加点，按住拖动连续刷（一次撤销）\n"
            "选择模式：空白拖动框选音符，拖音符移动，拖右侧把手变长条\n"
            "标尺或波形处直接拖动 = 移动当前时间；Shift+拖动 或 R 模式 = 框选时间区间\n"
            "空格 播放/暂停      F 打点（播放中随时按）\n"
            "Ctrl+Z / Ctrl+Y 撤销/重做      Del 删除选中\n"
            "Ctrl+A 全选      Ctrl+C/V 复制粘贴      Ctrl+D 向后复制\n"
            "数字键 1~9 切类型      Q/W 上下换行\n"
            "Ctrl+滚轮 缩放      Shift+滚轮 平移      中键拖动 平移\n"
            "L 设循环      M 节拍器      Ctrl+E 导出      Ctrl+Shift+V 导入视频\n"
            "可在下方自定义常用快捷键。"
        )
        lbl.setWordWrap(True)
        v.addWidget(lbl)
        self.btn_shortcuts = QPushButton(tr("自定义快捷键…"))
        self.btn_shortcuts.clicked.connect(self.customizeRequested.emit)
        v.addWidget(self.btn_shortcuts)
        root.addWidget(box2)
        root.addStretch(1)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(_scroll(inner))
        self.refresh()

    def refresh(self) -> None:
        s = self.settings
        self._loading = True
        self.ed_ffmpeg.setText(s.ffmpeg)
        self.sl_latency.setValue(s.latency_ms)
        self.sl_volume.setValue(s.volume)
        i = self.cb_rate.findData(s.rate)
        self.cb_rate.setCurrentIndex(max(0, i))
        self.sp_tap.setValue(s.tap_min_ms)
        self.chk_safe.setChecked(s.show_safe)
        self.chk_updates.setChecked(bool(s.check_updates))
        self._loading = False

    def _browse_ffmpeg(self) -> None:
        # macOS 的 ffmpeg 没有扩展名，原生对话框按扩展名过滤会选不中，
        # 所以 Mac 上直接用「所有文件」。
        flt = "ffmpeg (ffmpeg.exe);;所有文件 (*)" if os.name == "nt" else "所有文件 (*)"
        p, _ = QFileDialog.getOpenFileName(self, trf("选择 {name}", name=FFMPEG_NAME), "", flt)
        if p:
            self.ed_ffmpeg.setText(p)
            self._apply()

    def _apply(self, *_) -> None:
        if self._loading:
            return
        s = self.settings
        previous = (s.ffmpeg, s.latency_ms, s.tap_min_ms, s.check_updates)
        s.ffmpeg = self.ed_ffmpeg.text().strip() or find_ffmpeg()
        self.ed_ffmpeg.setText(s.ffmpeg)
        s.latency_ms = self.sl_latency.value()
        s.volume = self.sl_volume.value()
        s.rate = float(self.cb_rate.currentData())
        s.tap_min_ms = self.sp_tap.value()
        s.show_safe = self.chk_safe.isChecked()
        s.check_updates = self.chk_updates.isChecked()
        if previous != (s.ffmpeg, s.latency_ms, s.tap_min_ms, s.check_updates):
            s.save()
        self.changed.emit()
