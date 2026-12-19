"""音符类型面板。"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget,
)
from ...doc import Doc
from ...theme import SHAPE_LABELS, SHAPES, NoteStyle
from ...rendering.colors import paint_brush
from ..dialogs import choose_skin_image
from ..widgets import FloatSlider, ColorButton, _skin_label, _row


class NoteTypePanel(QWidget):
    """左侧：音符类型列表 + 当前类型外观。"""

    changed = Signal()
    orderChanged = Signal()

    def __init__(self, doc: Doc, parent=None):
        super().__init__(parent)
        self.doc = doc
        self._loading = False
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        root.addWidget(QLabel("音符类型"))
        self.list = QListWidget()
        self.list.setDragDropMode(QAbstractItemView.InternalMove)
        self.list.setMaximumHeight(160)
        self.list.currentRowChanged.connect(self._on_row)
        self.list.model().rowsMoved.connect(self._on_rows_moved)
        root.addWidget(self.list)

        btns = QHBoxLayout()
        b_add = QPushButton("＋")
        b_add.setToolTip("新建一种音符类型")
        b_dup = QPushButton("复制")
        b_del = QPushButton("－")
        b_del.setToolTip("删除选中的音符类型（其音符会一起删除）")
        b_add.clicked.connect(self.add_type)
        b_dup.clicked.connect(self.dup_type)
        b_del.clicked.connect(self.del_type)
        btns.addWidget(b_add)
        btns.addWidget(b_dup)
        btns.addWidget(b_del)
        btns.addStretch(1)
        root.addLayout(btns)

        box = QGroupBox("当前类型外观")
        form = QFormLayout(box)
        form.setLabelAlignment(Qt.AlignRight)
        self.ed_name = QLineEdit()
        self.ed_name.editingFinished.connect(self._apply_name)
        self.cb_shape = QComboBox()
        for s in SHAPES:
            self.cb_shape.addItem(SHAPE_LABELS[s], s)
        self.cb_shape.currentIndexChanged.connect(self._apply_shape)
        self.btn_color = ColorButton("#3fd2ea")
        self.btn_color.colorChanged.connect(self._apply_color)
        self.btn_outline = ColorButton("#141a20")
        self.btn_outline.colorChanged.connect(self._apply_outline)
        self.sl_size = FloatSlider(0.3, 2.5, 1.0, 0.01, 2, "×")
        self.sl_size.valueChanged.connect(self._apply_size)
        self.sl_glow = FloatSlider(0.0, 1.0, 0.0, 0.01, 2)
        self.sl_glow.valueChanged.connect(self._apply_glow)
        self.sl_ow = FloatSlider(0.0, 0.3, 0.10, 0.005, 3)
        self.sl_ow.valueChanged.connect(self._apply_ow)
        self.cb_feedback = QComboBox()
        self.cb_feedback.addItem("自动（按大小建议）", "auto")
        self.cb_feedback.addItem("A · 浅下沉（圆点膨胀）", "A")
        self.cb_feedback.addItem("B · 深下沉（放大+抖动）", "B")
        self.cb_feedback.addItem("C · 微下沉（无特效）", "C")
        self.cb_feedback.setToolTip(
            "仅哑铃判定点生效：这类音符命中时，长条下沉到浅处还是深处、"
            "以及用哪种命中反馈动画。默认按尺寸给建议，可手动指定。")
        self.cb_feedback.currentIndexChanged.connect(self._apply_feedback)
        self.btn_img = QPushButton("导入图像…")
        self.btn_img_clear = QPushButton("恢复形状")
        self.lbl_img = QLabel("未设置")
        self.lbl_img.setStyleSheet("color:#8b949e;")
        self.btn_img.clicked.connect(self._pick_image)
        self.btn_img_clear.clicked.connect(self._clear_image)
        form.addRow("名称", self.ed_name)
        form.addRow("形状", self.cb_shape)
        form.addRow("颜色", self.btn_color)
        form.addRow("描边色", self.btn_outline)
        form.addRow("大小", self.sl_size)
        form.addRow("描边宽", self.sl_ow)
        form.addRow("外发光", self.sl_glow)
        form.addRow("命中反馈", self.cb_feedback)
        form.addRow("图像皮肤", _row(self.btn_img, self.btn_img_clear))
        form.addRow("", self.lbl_img)
        root.addWidget(box)

        tip = QLabel("提示：在时间轴上单击=加点，拖拽=移动，\n拖尾部=长条，右键=更多操作。")
        tip.setStyleSheet("color:#8b949e;")
        root.addWidget(tip)
        root.addStretch(1)
        self.refresh()

    # ---------------------------------------------------------------- 数据
    def refresh(self) -> None:
        self._loading = True
        rows = self.doc.project.theme.active_rows()
        self.list.clear()
        for key in rows:
            st = self.doc.project.theme.style(key)
            item = QListWidgetItem(self._chip(st.color, st.image), st.name)
            item.setData(Qt.UserRole, key)
            self.list.addItem(item)
        idx = max(0, min(len(rows) - 1, self.doc.state.current_lane))
        self.list.setCurrentRow(idx)
        self._loading = False
        self._load_style()

    def _chip(self, color: str, image: str = "") -> QIcon:
        pm = QPixmap(16, 16)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, True)
        drawn = False
        if image:
            src = None
            if image.startswith("data:"):
                # data URI（base64 嵌入的皮肤）：解码后加载
                try:
                    import base64
                    _header, b64 = image.split(",", 1)
                    raw = base64.b64decode(b64)
                    src = QPixmap()
                    if not src.loadFromData(raw):
                        src = None
                except Exception:
                    src = None
            else:
                src = QPixmap(image)
                if src.isNull():
                    src = None
            if src is not None:
                p.drawPixmap(1, 1, src.scaled(14, 14, Qt.KeepAspectRatio,
                                              Qt.SmoothTransformation))
                drawn = True
        if not drawn:
            p.setBrush(paint_brush(color, QRectF(1, 1, 14, 14)))
            p.setPen(QColor("#0b0d10"))
            p.drawRoundedRect(1, 1, 14, 14, 3, 3)
        p.end()
        return QIcon(pm)

    def current_key(self) -> str:
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else ""

    def _load_style(self) -> None:
        key = self.current_key()
        if not key:
            return
        st = self.doc.project.theme.style(key)
        self._loading = True
        self.ed_name.setText(st.name)
        i = self.cb_shape.findData(st.shape)
        self.cb_shape.setCurrentIndex(max(0, i))
        self.btn_color.setColor(st.color)
        self.btn_outline.setColor(st.outline)
        self.sl_size.setValue(st.size)
        self.sl_ow.setValue(st.outline_w)
        self.sl_glow.setValue(st.glow)
        i = self.cb_feedback.findData(str(getattr(st, "feedback", "auto") or "auto"))
        self.cb_feedback.setCurrentIndex(max(0, i))
        self.lbl_img.setText(_skin_label(st.image))
        self._loading = False

    def _on_row(self, row: int) -> None:
        if self._loading or row < 0:
            return
        self.doc.state.current_lane = row
        self._load_style()
        self.changed.emit()

    def _on_rows_moved(self, *args) -> None:
        if self._loading:
            return
        order = [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]
        before = self.doc.snapshot(include_theme=True)
        self.doc.project.theme.order = order
        # 重排音符所属行
        for n in self.doc.project.chart.notes:
            if n.type in order:
                n.lane = order.index(n.type)
        self.doc.commit_external("调整行顺序", before)
        self.orderChanged.emit()

    # ---------------------------------------------------------------- 编辑
    def _apply(self, fn) -> None:
        if self._loading:
            return
        key = self.current_key()
        if not key:
            return
        st = self.doc.project.theme.style(key)
        fn(st)
        self._update_current_item(st)
        self.doc.touch("外观")
        self.changed.emit()

    def _update_current_item(self, st: NoteStyle) -> None:
        it = self.list.currentItem()
        if it is None:
            return
        self._loading = True
        it.setText(st.name)
        it.setIcon(self._chip(st.color, st.image))
        self._loading = False

    def _apply_name(self) -> None:
        self._apply(lambda st: setattr(st, "name", self.ed_name.text() or st.key))
        self.orderChanged.emit()

    def _apply_shape(self) -> None:
        self._apply(lambda st: setattr(st, "shape", self.cb_shape.currentData()))

    def _apply_color(self) -> None:
        self._apply(lambda st: setattr(st, "color", self.btn_color.color()))

    def _apply_outline(self) -> None:
        self._apply(lambda st: setattr(st, "outline", self.btn_outline.color()))

    def _apply_size(self) -> None:
        self._apply(lambda st: setattr(st, "size", self.sl_size.value()))

    def _apply_ow(self) -> None:
        self._apply(lambda st: setattr(st, "outline_w", self.sl_ow.value()))

    def _apply_glow(self) -> None:
        self._apply(lambda st: setattr(st, "glow", self.sl_glow.value()))

    def _apply_feedback(self) -> None:
        kind = self.cb_feedback.currentData()
        self._apply(lambda st: setattr(st, "feedback", kind))

    def _pick_image(self) -> None:
        path = choose_skin_image(self)
        if not path:
            return
        self._apply(lambda st: setattr(st, "image", path))
        self._load_style()

    def _clear_image(self) -> None:
        self._apply(lambda st: setattr(st, "image", ""))
        self._load_style()

    def add_type(self) -> None:
        th = self.doc.project.theme
        i = 1
        while f"type{i}" in th.styles:
            i += 1
        key = f"type{i}"
        th.styles[key] = NoteStyle(key, f"新类型{i}", "diamond", "#ffb02e", "#141a20", 0.10, 1.0, 0.0)
        th.order.append(key)
        self.doc.state.current_lane = len(th.active_rows()) - 1
        self.doc.touch("新建类型")
        self.refresh()
        self.changed.emit()
        self.orderChanged.emit()

    def dup_type(self) -> None:
        key = self.current_key()
        if not key:
            return
        th = self.doc.project.theme
        src = th.style(key)
        i = 1
        while f"{key}_copy{i}" in th.styles:
            i += 1
        nk = f"{key}_copy{i}"
        import copy as _copy

        th.styles[nk] = NoteStyle.from_dict(_copy.deepcopy(src.to_dict()))
        th.styles[nk].key = nk
        th.styles[nk].name = src.name + "副本"
        th.order.append(nk)
        self.doc.touch("复制类型")
        self.refresh()
        self.changed.emit()
        self.orderChanged.emit()

    def del_type(self) -> None:
        key = self.current_key()
        if not key:
            return
        th = self.doc.project.theme
        if len(th.active_rows()) <= 1:
            return
        victims = [n for n in self.doc.project.chart.notes if n.type == key]

        def fn():
            th.order = [k for k in th.order if k != key]
            th.styles.pop(key, None)
            if victims:
                self.doc.project.chart.remove_many(victims)

        self.doc.edit("删除类型", fn, include_theme=True)
        self.doc.state.current_lane = 0
        self.refresh()
        self.changed.emit()
        self.orderChanged.emit()
