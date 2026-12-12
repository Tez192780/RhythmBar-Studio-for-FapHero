"""导出面板。"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)
from ...doc import Doc
from ...exporter import compute_range, estimate_size_mb
from ...i18n import tr, trf
from ...model import FORMATS, ExportSettings
from ...theme import PRESETS
from ..widgets import _scroll, _row


class ExportPanel(QWidget):
    """导出设置：预设 → 格式 → 画面 → 时间范围 → 输出，并实时给体积估算。"""

    exportRequested = Signal()
    stillRequested = Signal()
    changed = Signal()

    # 一键预设：(显示名, 宽, 高, 帧率)
    PRESETS = [
        ("节奏条 1080p", 1920, 120, 60),
        ("节奏条 4K", 3840, 240, 60),
        ("细条 720p", 1280, 80, 60),
        ("整帧 1080p", 1920, 1080, 60),
        ("竖屏 1080×1920", 1080, 1920, 60),
    ]

    # 带透明通道的封装
    ALPHA_FORMATS = ("mov_prores", "mov_qtrle", "webm_vp9", "webm_vp8", "png_seq")

    def __init__(self, doc: Doc, parent=None):
        super().__init__(parent)
        self.doc = doc
        self._loading = False
        self._custom_size = False
        inner = QWidget()
        root = QVBoxLayout(inner)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        # ---------------------------------------------------------- 快捷预设
        box0 = QGroupBox("快捷预设")
        v0 = QVBoxLayout(box0)
        v0.setSpacing(4)
        grid = QHBoxLayout()
        grid.setSpacing(4)
        for name, w, h, fps in self.PRESETS:
            b = QPushButton(name)
            b.setToolTip(trf("{w}×{h} @ {fps}fps", w=w, h=h, fps=fps))
            b.clicked.connect(
                lambda _=False, a=w, c=h, f=fps: self._apply_preset(a, c, f))
            grid.addWidget(b)
        v0.addLayout(grid)
        tip0 = QLabel(tr("点一下就套用尺寸与帧率；帧率越高文件越大，卡点条一般 60fps 足够顺。"))
        tip0.setWordWrap(True)
        tip0.setStyleSheet("color:#8b949e;")
        v0.addWidget(tip0)
        root.addWidget(box0)

        # ---------------------------------------------------------- 格式
        box = QGroupBox("格式")
        f = QFormLayout(box)
        self.cb_fmt = QComboBox()
        for key, label in FORMATS.items():
            self.cb_fmt.addItem(label, key)
        self.cb_fmt.currentIndexChanged.connect(self._apply)
        self.lbl_alpha = QLabel()
        self.lbl_alpha.setWordWrap(True)
        self.cb_quality = QComboBox()
        self.cb_quality.addItem(tr("快速（体积大 / 快）"), "fast")
        self.cb_quality.addItem(tr("标准"), "balanced")
        self.cb_quality.addItem(tr("高质量（慢）"), "high")
        self.cb_quality.setToolTip(tr("只对 VP9 / VP8 / MP4 这类有损编码有效"))
        self.cb_quality.currentIndexChanged.connect(self._apply)
        self.sp_fps = QSpinBox()
        self.sp_fps.setRange(1, 240)
        self.sp_fps.setToolTip(tr("60fps 的文件体积约为 30fps 的 2 倍；节奏条一般 30fps 就够"))
        self.sp_fps.valueChanged.connect(self._apply)
        f.addRow(tr("封装 / 编码"), self.cb_fmt)
        f.addRow("", self.lbl_alpha)
        f.addRow(tr("质量"), self.cb_quality)
        f.addRow(tr("帧率"), self.sp_fps)
        root.addWidget(box)

        # ---------------------------------------------------------- 画面
        box2 = QGroupBox("画面")
        f2 = QFormLayout(box2)
        self.cb_size = QComboBox()
        for w, h in ((1920, 120), (2560, 160), (1280, 80), (3840, 240), (1920, 1080)):
            self.cb_size.addItem(f"{w}×{h}", (w, h))
        self.cb_size.addItem(tr("自定义"), None)
        self.cb_size.currentIndexChanged.connect(self._on_size_changed)
        self.sp_w = QSpinBox()
        self.sp_w.setRange(16, 7680)
        self.sp_w.setSingleStep(2)
        self.sp_w.valueChanged.connect(self._apply)
        self.sp_h = QSpinBox()
        self.sp_h.setRange(16, 4320)
        self.sp_h.setSingleStep(2)
        self.sp_h.valueChanged.connect(self._apply)
        self.cb_ss = QComboBox()
        for s, label in ((1, tr("1× 快")), (2, tr("2× 抗锯齿（推荐）")), (3, tr("3× 最锐利"))):
            self.cb_ss.addItem(label, s)
        self.cb_ss.setToolTip(tr("导出时按倍数放大再缩回，边缘更干净；3× 明显更慢"))
        self.cb_ss.currentIndexChanged.connect(self._apply)
        self.cb_valign = QComboBox()
        self.cb_valign.addItem(tr("居中"), "center")
        self.cb_valign.addItem(tr("靠上"), "top")
        self.cb_valign.addItem(tr("靠下"), "bottom")
        self.cb_valign.setToolTip(tr("导出整帧（比如 1920×1080）时，条带放在画面的哪个位置"))
        self.cb_valign.currentIndexChanged.connect(self._apply)
        f2.addRow(tr("尺寸预设"), self.cb_size)
        f2.addRow(tr("宽 × 高"), _row(self.sp_w, QLabel("×"), self.sp_h))
        f2.addRow(tr("超采样"), self.cb_ss)
        f2.addRow(tr("条带位置"), self.cb_valign)
        root.addWidget(box2)

        # ------------------------------------------------------ 时间范围
        box3 = QGroupBox("时间范围")
        f3 = QFormLayout(box3)
        self.cb_range = QComboBox()
        self.cb_range.addItem(tr("整首音频"), "song")
        self.cb_range.addItem(tr("从第一个音符到最后一个音符"), "notes")
        self.cb_range.addItem(tr("自定义区间"), "custom")
        self.cb_range.currentIndexChanged.connect(self._apply)
        self.sp_start = QDoubleSpinBox()
        self.sp_start.setRange(0, 3600000)
        self.sp_start.setDecimals(0)
        self.sp_start.setSuffix(" ms")
        self.sp_start.valueChanged.connect(self._apply)
        self.sp_end = QDoubleSpinBox()
        self.sp_end.setRange(0, 3600000)
        self.sp_end.setDecimals(0)
        self.sp_end.setSuffix(" ms")
        self.sp_end.valueChanged.connect(self._apply)
        self.sp_pad = QDoubleSpinBox()
        self.sp_pad.setRange(0, 20000)
        self.sp_pad.setDecimals(0)
        self.sp_pad.setSuffix(" ms")
        self.sp_pad.setToolTip(tr("最后一个音符之后再多留一点，剪辑时不容易切断"))
        self.sp_pad.valueChanged.connect(self._apply)
        f3.addRow(tr("范围"), self.cb_range)
        f3.addRow(tr("起点 / 终点"), _row(self.sp_start, self.sp_end))
        f3.addRow(tr("末尾留白"), self.sp_pad)
        root.addWidget(box3)

        # ---------------------------------------------------------- 输出
        box4 = QGroupBox("输出")
        f4 = QFormLayout(box4)
        self.ed_out = QLineEdit()
        self.ed_out.editingFinished.connect(self._apply)
        b_browse = QPushButton("…")
        b_browse.setFixedWidth(30)
        b_browse.clicked.connect(self._browse)
        f4.addRow(tr("文件"), _row(self.ed_out, b_browse))
        self.chk_open = QCheckBox(tr("完成后打开所在文件夹"))
        self.chk_open.toggled.connect(self._apply)
        f4.addRow("", self.chk_open)
        root.addWidget(box4)

        row = QHBoxLayout()
        self.btn_export = QPushButton(tr("导出视频"))
        self.btn_export.setMinimumHeight(34)
        self.btn_export.clicked.connect(self.exportRequested.emit)
        b_still = QPushButton(tr("导出当前帧 PNG"))
        b_still.clicked.connect(self.stillRequested.emit)
        b_reset = QPushButton(tr("恢复默认"))
        b_reset.setToolTip(tr("只重置格式与画面参数，输出路径保留"))
        b_reset.clicked.connect(self.reset_defaults)
        row.addWidget(self.btn_export, 2)
        row.addWidget(b_still, 1)
        row.addWidget(b_reset, 1)
        root.addLayout(row)

        self.lbl_estimate = QLabel()
        self.lbl_estimate.setWordWrap(True)
        self.lbl_estimate.setStyleSheet("color:#ffd166;")
        root.addWidget(self.lbl_estimate)

        self.lbl_hint = QLabel()
        self.lbl_hint.setWordWrap(True)
        self.lbl_hint.setStyleSheet("color:#8b949e;")
        root.addWidget(self.lbl_hint)
        root.addStretch(1)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(_scroll(inner))
        self.refresh()

    # ------------------------------------------------------------- 预设
    def _apply_preset(self, w: int, h: int, fps: int) -> None:
        if self._loading:
            return
        ex = self.doc.project.export
        ex.width, ex.height, ex.fps = int(w), int(h), int(fps)
        self._custom_size = False
        self.refresh()
        self.changed.emit()

    def reset_defaults(self) -> None:
        """恢复导出默认值（输出路径保留）。"""
        if self._loading:
            return
        ex = self.doc.project.export
        d = ExportSettings()
        keep_out, keep_open = ex.output, ex.open_after
        for k, v in d.to_dict().items():
            setattr(ex, k, v)
        ex.output, ex.open_after = keep_out, keep_open
        self._custom_size = False
        self.refresh()
        self.changed.emit()

    # ------------------------------------------------------------- 尺寸
    def _on_size_changed(self, *_) -> None:
        if self._loading:
            return
        self._custom_size = self.cb_size.currentData() is None
        self._update_size_enabled()
        self._apply()

    def _update_size_enabled(self) -> None:
        self.sp_w.setEnabled(self._custom_size)
        self.sp_h.setEnabled(self._custom_size)

    def reset_size_mode(self) -> None:
        """切换工程时重新按工程尺寸匹配预设/自定义。"""
        self._custom_size = False

    # ------------------------------------------------------------- 刷新
    def refresh(self) -> None:
        self._loading = True
        ex = self.doc.project.export
        i = self.cb_fmt.findData(ex.fmt)
        self.cb_fmt.setCurrentIndex(max(0, i))
        i = self.cb_quality.findData(ex.quality)
        self.cb_quality.setCurrentIndex(max(0, i))
        self.sp_fps.setValue(int(ex.fps))
        # 自定义尺寸要保留“自定义”选择，不能因为宽高刚好等于某个预设就被吸回去。
        target_size = (int(ex.width), int(ex.height))
        j = -1
        if not self._custom_size:
            for k in range(self.cb_size.count()):
                data = self.cb_size.itemData(k)
                if isinstance(data, (tuple, list)) and len(data) == 2:
                    if (int(data[0]), int(data[1])) == target_size:
                        j = k
                        break
            if j < 0:
                self._custom_size = True
        if self._custom_size:
            j = self.cb_size.count() - 1
        self.cb_size.setCurrentIndex(max(0, j))
        self.sp_w.setValue(int(ex.width))
        self.sp_h.setValue(int(ex.height))
        self._update_size_enabled()
        i = self.cb_ss.findData(int(ex.supersample))
        self.cb_ss.setCurrentIndex(max(0, i))
        i = self.cb_valign.findData(ex.bar_valign)
        self.cb_valign.setCurrentIndex(max(0, i))
        i = self.cb_range.findData(ex.range_mode)
        self.cb_range.setCurrentIndex(max(0, i))
        self.sp_start.setValue(float(ex.t_start))
        self.sp_end.setValue(float(ex.t_end))
        self.sp_pad.setValue(float(ex.padding_ms))
        self.ed_out.setText(ex.output)
        self.chk_open.setChecked(bool(ex.open_after))
        self._loading = False
        self._sync_enabled()
        self._hint()

    def _sync_enabled(self) -> None:
        """按封装类型禁用没意义的选项。"""
        ex = self.doc.project.export
        has_alpha = ex.fmt in self.ALPHA_FORMATS
        self.lbl_alpha.setText(
            tr("带透明通道：导入剪辑软件后直接叠在画面上") if has_alpha
            else tr("无透明通道：导入后把混合模式设为「滤色 / 变亮」去掉黑底"))
        self.lbl_alpha.setStyleSheet("color:#8ab4f8;" if has_alpha else "color:#ffb86b;")
        self.cb_quality.setEnabled(ex.fmt not in ("png_seq", "mov_prores", "mov_qtrle"))
        # 条带位置只在“整帧导出”时有意义（画布比条带本身高很多）
        full_frame = float(ex.height) > max(240.0, float(ex.width) * 0.25)
        self.cb_valign.setEnabled(full_frame)
        is_custom = ex.range_mode == "custom"
        self.sp_start.setEnabled(is_custom)
        self.sp_end.setEnabled(is_custom)
        self.sp_pad.setEnabled(not is_custom)

    def _duration_ms(self) -> float:
        project = self.doc.project
        lo, hi = compute_range(project, project.media_end_ms())
        return max(0.0, hi - lo)

    def _hint(self) -> None:
        ex = self.doc.project.export
        f = ex.fmt
        tips = {
            "mov_prores": tr("ProRes 4444：PR / AE / 达芬奇 直接拖进去就有透明通道，体积很大。"),
            "mov_qtrle": tr("QuickTime 动画：剪映等软件兼容好，纯色图形体积中等，推荐先用这个。"),
            "webm_vp9": tr("VP9 alpha：体积最小（约为 qtrle 的 1/15），Chrome / 部分剪辑软件支持；导入前先试一下。"),
            "webm_vp8": tr("VP8 alpha：兼容老一点的解码器，体积比 VP9 稍大。"),
            "png_seq": tr("PNG 序列：每次在所选目录中新建独立的 frames 子目录，避免覆盖已有图片。"),
            "mp4_black": tr("黑底 MP4：没有透明通道，在剪辑软件里把混合模式设为「滤色 / 变亮」即可去掉黑底，体积小。"),
        }
        self.lbl_hint.setText(tips.get(f, ""))
        self.refresh_estimate()

    def refresh_estimate(self):
        ex = self.doc.project.export
        f = ex.fmt
        dur = self._duration_ms()
        frames = max(1, round(dur / 1000.0 * max(1, int(ex.fps))))
        est = estimate_size_mb(f, ex.width, ex.height, frames)
        self.lbl_estimate.setText(trf(
            "预计 {dur:.1f}s · {frames} 帧 · 约 {size:.0f} MB（{w}×{h}@{fps}fps，内容不同会有差异）",
            dur=dur / 1000.0, frames=frames, size=est,
            w=ex.width, h=ex.height, fps=ex.fps))

    def _browse(self) -> None:
        ex = self.doc.project.export
        if ex.fmt == "png_seq":
            d = QFileDialog.getExistingDirectory(self, tr("选择 PNG 序列输出文件夹"))
            if d:
                self.ed_out.setText(d)
        else:
            ext = {"mov_prores": "mov", "mov_qtrle": "mov", "webm_vp9": "webm",
                   "webm_vp8": "webm", "mp4_black": "mp4"}.get(ex.fmt, "mov")
            path, _ = QFileDialog.getSaveFileName(self, tr("导出为"),
                                                  self.ed_out.text() or f"bar.{ext}",
                                                  f"*.{ext}")
            if path:
                self.ed_out.setText(path)
        self._apply()

    def _apply(self, *_) -> None:
        if self._loading:
            return
        ex = self.doc.project.export
        if (ex.fmt == "png_seq") != (self.cb_fmt.currentData() == "png_seq"):
            self.ed_out.clear()  # 文件与序列目录不可共用同一目标。
        ex.fmt = self.cb_fmt.currentData()
        ex.quality = self.cb_quality.currentData()
        ex.fps = int(self.sp_fps.value())
        size = self.cb_size.currentData()
        if size:
            ex.width, ex.height = int(size[0]), int(size[1])
            self.sp_w.setValue(ex.width)
            self.sp_h.setValue(ex.height)
        else:
            ex.width, ex.height = int(self.sp_w.value()), int(self.sp_h.value())
        ex.supersample = int(self.cb_ss.currentData())
        ex.bar_valign = self.cb_valign.currentData()
        ex.range_mode = self.cb_range.currentData()
        ex.t_start = float(self.sp_start.value())
        ex.t_end = float(self.sp_end.value())
        ex.padding_ms = float(self.sp_pad.value())
        ex.output = self.ed_out.text()
        ex.open_after = self.chk_open.isChecked()
        self._sync_enabled()
        self._hint()
        self.changed.emit()
