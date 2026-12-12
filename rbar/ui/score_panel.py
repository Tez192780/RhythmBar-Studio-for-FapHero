"""难度评分面板（内置 BeatBar Difficulty Scorer v0.10）。"""

from __future__ import annotations

import logging
import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtWidgets import (
    QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel,
    QMessageBox, QPlainTextEdit, QPushButton, QRadioButton, QVBoxLayout, QWidget,
)

from .. import score as scorer
from ..doc import Doc
from ..storage import atomic_text, write_json
from ..tasks import Task
from ..i18n import current_language, tr, trf
from ..score import card, i18n as si18n, model
from .widgets import _scroll


class ScorePanel(QWidget):
    """给当前工程或其他作品打分。"""

    changed = Signal()

    def __init__(self, doc: Doc, parent=None):
        super().__init__(parent)
        self.doc = doc
        self._files: list[str] = []
        self._last_rows: list[tuple[str, dict]] = []
        self._last_kind = ""          # "card" | "table"
        self._busy = False
        self._score_sig = None        # 打分时的谱面指纹
        self._stale = False           # 谱面改过、结果可能过期

        inner = QWidget()
        root = QVBoxLayout(inner)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        # ------------------------------------------------------------ 数据来源
        box1 = QGroupBox(tr("数据来源"))
        v1 = QVBoxLayout(box1)
        row_src = QHBoxLayout()
        self.rb_project = QRadioButton(tr("当前工程（无需保存）"))
        self.rb_files = QRadioButton(tr("导入文件（.rbarproj / .csv）"))
        self.rb_project.setChecked(True)
        row_src.addWidget(self.rb_project)
        row_src.addWidget(self.rb_files)
        row_src.addStretch(1)
        v1.addLayout(row_src)

        row_pick = QHBoxLayout()
        self.lbl_src = QLabel("")
        self.lbl_src.setWordWrap(True)
        self.btn_pick = QPushButton(tr("导入文件…"))
        self.btn_clear = QPushButton(tr("清空"))
        row_pick.addWidget(self.lbl_src, 1)
        row_pick.addWidget(self.btn_pick)
        row_pick.addWidget(self.btn_clear)
        v1.addLayout(row_pick)

        f1 = QFormLayout()
        self.sp_bpm = QDoubleSpinBox()
        self.sp_bpm.setRange(0.0, 400.0)
        self.sp_bpm.setDecimals(2)
        self.sp_bpm.setSingleStep(0.1)
        self.sp_bpm.setSpecialValueText(tr("自动"))
        self.sp_bpm.setSuffix(" BPM")
        self.sp_bpm.setToolTip(tr("只对带 per8 列的 CSV 有意义；0 = 用文件里的值"))
        self.sp_total = QDoubleSpinBox()
        self.sp_total.setRange(0.0, 1_000_000.0)
        self.sp_total.setDecimals(0)
        self.sp_total.setSingleStep(50.0)
        self.sp_total.setSpecialValueText(tr("自动"))
        self.sp_total.setToolTip(tr("总 Beat 数，用于消除计时误差；0 = 用文件里的值"))
        f1.addRow(tr("BPM 覆盖"), self.sp_bpm)
        f1.addRow(tr("总 Beat 覆盖"), self.sp_total)
        v1.addLayout(f1)

        row_run = QHBoxLayout()
        self.btn_score = QPushButton(tr("评分"))
        self.btn_score.setDefault(True)
        self.btn_batch = QPushButton(tr("批量对比表"))
        self.lbl_state = QLabel("")
        self.lbl_state.setStyleSheet("color:#8b949e;")
        row_run.addWidget(self.btn_score)
        row_run.addWidget(self.btn_batch)
        row_run.addWidget(self.lbl_state, 1)
        v1.addLayout(row_run)

        self.lbl_calib = QLabel("")
        self.lbl_calib.setWordWrap(True)
        self.lbl_calib.setStyleSheet("color:#8b949e;")
        v1.addWidget(self.lbl_calib)
        root.addWidget(box1)

        # ------------------------------------------------------------ 评分结果
        box2 = QGroupBox(tr("评分结果"))
        v2 = QVBoxLayout(box2)
        self.txt = QPlainTextEdit()
        self.txt.setReadOnly(True)
        f = QFont("Consolas")
        if not f.exactMatch():
            f = QFont("Cascadia Mono")
        f.setStyleHint(QFont.Monospace)
        f.setPointSize(10)
        self.txt.setFont(f)
        self.txt.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.txt.setMinimumHeight(320)
        v2.addWidget(self.txt, 1)

        row_out = QHBoxLayout()
        self.btn_copy = QPushButton(tr("复制"))
        self.btn_save = QPushButton(tr("保存 .txt"))
        row_out.addWidget(self.btn_copy)
        row_out.addWidget(self.btn_save)
        row_out.addStretch(1)
        v2.addLayout(row_out)
        row_out2 = QHBoxLayout()
        self.btn_json = QPushButton(tr("导出 JSON"))
        self.btn_png = QPushButton(tr("导出 PNG"))
        row_out2.addWidget(self.btn_json)
        row_out2.addWidget(self.btn_png)
        row_out2.addStretch(1)
        v2.addLayout(row_out2)

        self.lbl_disc = QLabel("")
        self.lbl_disc.setWordWrap(True)
        self.lbl_disc.setStyleSheet("color:#8b949e;")
        v2.addWidget(self.lbl_disc)

        self.lbl_model = QLabel(trf("评分模型 {v} · 移植自 BeatBar Difficulty Scorer（MIT）",
                                    v=model.MODEL_VERSION))
        self.lbl_model.setStyleSheet("color:#8b949e;")
        self.lbl_model.setWordWrap(True)
        v2.addWidget(self.lbl_model)
        root.addWidget(box2, 1)
        root.addStretch(1)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(_scroll(inner))

        self.btn_pick.clicked.connect(self._pick_files)
        self.btn_clear.clicked.connect(self._clear_files)
        self.btn_score.clicked.connect(self.score_current)
        self.btn_batch.clicked.connect(self.batch_table)
        self.btn_copy.clicked.connect(self._copy)
        self.btn_save.clicked.connect(self._save_txt)
        self.btn_json.clicked.connect(self._save_json)
        self.btn_png.clicked.connect(self._save_png)
        self.rb_files.toggled.connect(lambda _on: self._update_source_label())
        self.rb_project.toggled.connect(lambda _on: self._update_source_label())
        self.doc.changed.connect(self._on_doc_changed)
        self.refresh()

    # ------------------------------------------------------------- 语言
    def _lang(self) -> str:
        lg = current_language()
        return lg if lg in si18n.T else "zh"

    # ------------------------------------------------------------- 刷新
    def refresh(self) -> None:
        lang = self._lang()
        self.lbl_calib.setText(si18n.t(lang, "calib_note"))
        self.lbl_disc.setText(si18n.t(lang, "disc_full"))
        self._update_source_label()
        if self._last_rows:
            self._render_result()
        else:
            self.txt.setPlainText(tr("点「评分」给当前工程打分，或「导入文件…」评估其他作品。"))

    def _update_source_label(self) -> None:
        if self.rb_files.isChecked():
            if self._files:
                names = ", ".join(os.path.basename(p) for p in self._files[:4])
                if len(self._files) > 4:
                    names += "…"
                self.lbl_src.setText(trf("已选 {n} 个文件：{names}",
                                         n=len(self._files), names=names))
            else:
                self.lbl_src.setText(tr("尚未选择文件"))
        else:
            path = getattr(self.doc.project, "path", "") or ""
            name = os.path.basename(path) if path else tr("未命名工程")
            self.lbl_src.setText(trf("{name}（{n} 个音符）",
                                     name=name, n=len(self.doc.project.chart.notes)))

    def project_changed(self):
        if self._score_sig is not None:
            self._score_sig = None
            self._last_rows = []
            self._stale = False
            self._update_state()

    def _chart_sig(self):
        return id(self.doc.project), self.doc.note_revision

    def _on_doc_changed(self, _label: str = "") -> None:
        if self.doc.last_changes.notes_changed:
            self._update_source_label()
        if self._score_sig is not None and not self._stale and self._score_sig != self._chart_sig():
            self._stale = True
            self._update_state()

    def _update_state(self) -> None:
        parts = []
        if self._last_rows:
            parts.append(trf("{n} 项 · 模型 {v}",
                             n=len(self._last_rows), v=model.MODEL_VERSION))
        if self._stale:
            parts.append(tr("谱面已修改，分数可能已过期（重新点「评分」）"))
        self.lbl_state.setText("　·　".join(parts))

    def _bpm(self):
        v = float(self.sp_bpm.value())
        return v if v > 0 else None

    def _total(self):
        v = float(self.sp_total.value())
        return v if v > 0 else None

    def _render_result(self) -> None:
        lang = self._lang()
        if len(self._last_rows) == 1 and self._last_kind == "card":
            name, m = self._last_rows[0]
            self.txt.setPlainText(card.render(m, name, lang))
        else:
            self.txt.setPlainText(card.table(self._last_rows, lang))

    # ------------------------------------------------------------- 动作
    def _pick_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, tr("导入文件"), os.getcwd(), "BeatBar (*.rbarproj *.csv *.txt)")
        if not paths:
            return
        self._files = list(paths)
        self.rb_files.setChecked(True)
        self._update_source_label()

    def _clear_files(self) -> None:
        self._files = []
        self.rb_project.setChecked(True)
        self._update_source_label()

    def _busy_on(self, text: str) -> None:
        self._busy = True
        self.lbl_state.setText(text)
        self.setCursor(Qt.WaitCursor)

    def _busy_off(self) -> None:
        self._busy = False
        self.unsetCursor()

    def score_current(self) -> None:
        if self._busy:
            return
        if self.rb_files.isChecked():
            if not self._files:
                QMessageBox.information(self, tr("难度评分"), tr("请先选择文件。"))
                return
            files, bpm, total = tuple(self._files), self._bpm(), self._total()
            self._busy_on(tr("正在计算…"))

            def score_files(is_cancelled):
                rows, bad = [], []
                for path in files:
                    if is_cancelled():
                        break
                    try:
                        rows.append(scorer.score_file(path, bpm, total))
                    except Exception as exc:
                        bad.append((os.path.basename(path), str(exc)))
                return rows, bad

            task = Task(score_files, parent=self, cancellable=True)
            task.done.connect(lambda result: self._show_score(*result, sig=None))
            task.failed.connect(self._score_failed)
            task.start()
            return
        if not self.doc.project.chart.notes:
            QMessageBox.information(self, tr("难度评分"), tr("当前工程还没有音符。"))
            return
        self._busy_on(tr("正在计算…"))
        try:
            self._show_score([scorer.score_project(self.doc.project)], [], self._chart_sig())
        except Exception as exc:
            self._score_failed(str(exc))

    def _score_failed(self, message):
        self._busy_off()
        QMessageBox.warning(self, tr("解析失败"), message)

    def _show_score(self, rows, bad, sig):
        self._busy_off()
        self._last_rows = rows
        self._last_kind = "card" if len(rows) == 1 else "table"
        self._score_sig = sig
        self._stale = False
        if rows:
            self._render_result()
        else:
            self.txt.setPlainText("\n".join(f"{n}: {e}" for n, e in bad))
        self._update_source_label()
        if bad:
            self.lbl_state.setText(trf("{ok} 项成功，{bad} 项失败", ok=len(rows), bad=len(bad)))
        elif rows:
            self._update_state()

    def batch_table(self) -> None:
        if not self._files:
            QMessageBox.information(self, tr("难度评分"), tr("请先选择文件。"))
            return
        self.rb_files.setChecked(True)
        self.score_current()

    # ------------------------------------------------------------- 导出
    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(self.txt.toPlainText())
        self.lbl_state.setText(tr("已复制到剪贴板。"))

    def _save_txt(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, tr("保存 .txt"), "score.txt",
                                              "Text (*.txt)")
        if not path:
            return
        try:
            with atomic_text(path) as f:
                f.write(self.txt.toPlainText())
        except Exception as e:  # noqa: BLE001
            logging.error("评分导出失败 %s：%s", path, e)
            QMessageBox.warning(self, tr("导出失败"), str(e))
            return
        self.lbl_state.setText(trf("已保存到 {p}", p=path))

    def json_payload(self) -> dict:
        """导出用 JSON 结构（与独立工具 --json 对齐）。"""
        data = []
        for name, m in self._last_rows:
            row = {"name": name}
            for k, v in m.items():
                if k == "challenges":
                    row[k] = [{kk: (round(float(vv), 4)
                                    if isinstance(vv, (int, float)) else vv)
                               for kk, vv in c.items()} for c in v]
                else:
                    row[k] = v
            data.append(row)
        return {"model": model.MODEL_VERSION, "scores": data}

    def _save_json(self) -> None:
        if not self._last_rows:
            QMessageBox.information(self, tr("难度评分"), tr("请先评分。"))
            return
        path, _ = QFileDialog.getSaveFileName(self, tr("导出 JSON"), "score.json",
                                              "JSON (*.json)")
        if not path:
            return
        try:
            write_json(path, self.json_payload(), indent=1)
        except Exception as e:  # noqa: BLE001
            logging.error("评分导出失败 %s：%s", path, e)
            QMessageBox.warning(self, tr("导出失败"), str(e))
            return
        self.lbl_state.setText(trf("已保存到 {p}", p=path))

    def _save_png(self) -> None:
        if not self._last_rows:
            QMessageBox.information(self, tr("难度评分"), tr("请先评分。"))
            return
        path, _ = QFileDialog.getSaveFileName(self, tr("导出 PNG"), "score.png",
                                              "PNG (*.png)")
        if not path:
            return
        name, m = self._last_rows[0]
        try:
            scorer.card_png(path, m, name, self._lang())
        except Exception as e:  # noqa: BLE001
            logging.error("评分导出失败 %s：%s", path, e)
            QMessageBox.warning(self, tr("导出失败"), str(e))
            return
        self.lbl_state.setText(trf("已保存到 {p}", p=path))
