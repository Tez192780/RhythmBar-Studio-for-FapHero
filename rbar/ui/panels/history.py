"""撤销历史面板。"""

from __future__ import annotations

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget,
)
from ...doc import Doc
from ...i18n import tr, trf


class HistoryPanel(QWidget):
    """右侧「历史」页：列出撤销栈的全部状态，点一下即可跳转。"""

    def __init__(self, doc: Doc, parent=None):
        super().__init__(parent)
        self.doc = doc
        self._loading = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)

        bar = QHBoxLayout()
        self.btn_undo = QPushButton(tr("撤销"))
        self.btn_redo = QPushButton(tr("重做"))
        self.btn_undo.clicked.connect(self._undo)
        self.btn_redo.clicked.connect(self._redo)
        bar.addWidget(self.btn_undo)
        bar.addWidget(self.btn_redo)
        bar.addStretch(1)
        lay.addLayout(bar)

        self.lst = QListWidget()
        self.lst.setAlternatingRowColors(True)
        self.lst.itemClicked.connect(self._jump)
        lay.addWidget(self.lst, 1)

        self.lbl = QLabel()
        self.lbl.setWordWrap(True)
        self.lbl.setStyleSheet("color:#8b949e;")
        lay.addWidget(self.lbl)

        self.refresh()

    def _undo(self) -> None:
        self.doc.undo()

    def _redo(self) -> None:
        self.doc.redo()

    def _jump(self, item) -> None:
        if self._loading or item is None:
            return
        self.doc.jump_to_history(self.lst.row(item))

    def refresh(self) -> None:
        self._loading = True
        try:
            hist = self.doc.history()
            cur = int(self.doc.history_index())
            self.lst.clear()
            for i, (label, is_cur) in enumerate(hist):
                it = QListWidgetItem(f"{i}. {tr(label)}")
                if is_cur:
                    it.setBackground(QColor("#2b3a55"))
                    it.setForeground(QColor("#ffd166"))
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
                self.lst.addItem(it)
            if 0 <= cur < self.lst.count():
                self.lst.setCurrentRow(cur)
                self.lst.scrollToItem(self.lst.item(cur))
            self.lbl.setText(trf("共 {n} 个状态，当前第 {i} 个；点击任意一行跳过去。",
                                 n=len(hist), i=cur))
            self.btn_undo.setEnabled(self.doc.can_undo())
            self.btn_redo.setEnabled(self.doc.can_redo())
        finally:
            self._loading = False
