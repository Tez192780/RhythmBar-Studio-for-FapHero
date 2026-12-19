"""上下文菜单及其编辑命令入口。"""

from __future__ import annotations

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QMenu
from ...core import notes, tempo
from ...i18n import tr, trf
from ...model import Note
from .constants import BPM_H, GUTTER, fmt_time


class TimelineMenu:
    # ------------------------------------------------------------ 右键菜单
    def _range_to_loop(self) -> None:
        st = self.doc.state
        if not st.has_range():
            return
        st.loop_a, st.loop_b = st.sel_t0, st.sel_t1
        st.loop_on = True
        st.loop_armed = False
        st.clear_range()          # 区间已经变成循环区间，别再叠一层高亮
        self.statusMessage.emit(trf(
            "循环区间：{a} → {b}（播放菜单或循环勾选框可取消）",
            a=fmt_time(st.loop_a), b=fmt_time(st.loop_b)))
        self.loopChanged.emit()
        self.update()

    def _clear_loop(self) -> None:
        st = self.doc.state
        st.loop_on = False
        st.loop_armed = False
        st.loop_a = st.loop_b = 0.0
        self.statusMessage.emit(tr("已清除循环区间"))
        self.loopChanged.emit()
        self.update()

    def _clear_range(self) -> None:
        self.doc.state.clear_range()
        self.update()

    def _command_text(self, label, command):
        key = self.shortcuts.get(command)
        return f"{tr(label)} ({key})" if key else tr(label)

    def _open_context_menu(self, pos: QPoint) -> None:
        chart = self.doc.project.chart
        st = self.doc.state
        menu = QMenu(self)
        if self.is_fx_row(pos.y()) and pos.x() >= GUTTER:
            i, j, _ = self._fx_target(pos)
            if i >= 0 and not st.effect_selected(i, j):
                self.doc.clear_selection()
                st.select_effects([(i, j)])
                self.effectSelected.emit(i)
                self.update()
            if st.selected_effect >= 0:
                menu.addAction(self._command_text("复制", "a_copy"), self._copy)
            if self._clipboard_effects:
                menu.addAction(self._command_text("粘贴到这里", "a_paste"), lambda: self._paste_at(pos))
            if not menu.isEmpty():
                menu.exec(self.mapToGlobal(pos))
            return
        clip_hit = self._clip_at_pos(pos)
        if clip_hit is not None:
            self._select_clip(clip_hit)
            menu.addAction(tr("在当前时间切分片段"), self.clipSplitRequested.emit)
            menu.addAction(tr("删除片段"), self.clipDeleteRequested.emit)
            menu.exec(self.mapToGlobal(pos))
            return
        has_clip = bool(getattr(self, "_clipboard_has", False))
        if st.has_range():
            menu.addAction(tr("在这个区间填充音符…"),
                           lambda: self.fillRequested.emit(st.sel_t0, st.sel_t1))
            menu.addAction(tr("把区间设为循环区间"), self._range_to_loop)
            menu.addAction(tr("清除区间选择"), self._clear_range)
            menu.addSeparator()
        if st.loop_on and st.loop_b > st.loop_a:
            menu.addAction(tr("清除循环区间"), self._clear_loop)
            menu.addSeparator()
        if pos.y() <= BPM_H:
            ms = self.snap(max(0.0, self.x_to_ms(pos.x())))
            clip = self.doc.project.audio_clip_at(ms)
            if clip is not None:
                self._select_clip(clip)
            if clip is not None:
                menu.addAction(tr("在此处添加 BPM 段…"),
                               lambda: self.bpmAddRequested.emit(ms))
                idx = self._bpm_at(pos)
                if 0 < idx < len(clip.timemap.segments):
                    menu.addAction(tr("编辑此 BPM 段…"),
                                   lambda: self.bpmEditRequested.emit(idx))
                    menu.addAction(tr("删除此 BPM 段"),
                                   lambda: self._remove_segment(idx))
            menu.exec(self.mapToGlobal(pos))
            return

        note = self._note_at(pos)
        if note is not None and note not in self.doc.selection:
            self.doc.set_selection([note])
        sel = list(self.doc.selection)
        if sel:
            type_menu = menu.addMenu(tr("改成类型"))
            for i, key in enumerate(self.rows()):
                sty = self.doc.project.theme.style(key)
                type_menu.addAction(f"{i + 1}. {sty.name}", lambda k=key: self._set_type(k))
            menu.addSeparator()
            menu.addAction(self._command_text("量化到网格", "a_quant"), lambda: self._quantize())
            menu.addAction(self._command_text("复制", "a_copy"), self._copy)
            menu.addAction(self._command_text("粘贴到这里", "a_paste"),
                           lambda: self._paste_at(pos))
            menu.addAction(self._command_text("向后复制一份", "a_dup"), self.duplicateRequested.emit)
            menu.addAction(self._command_text("删除", "delete"), self._delete_selected)
            menu.addSeparator()
            menu.addAction(tr("长条延长一小节"), lambda: self._extend_hold(1))
            menu.addAction(tr("长条缩短一小节"), lambda: self._extend_hold(-1))
        else:
            ms = self.snap(max(0.0, self.x_to_ms(pos.x())))
            row = self.row_at(pos.y())
            if has_clip:
                menu.addAction(self._command_text("粘贴到这里", "a_paste"), lambda: self._paste_at(pos))
                menu.addSeparator()
            menu.addAction(tr("在此添加音符"), lambda: self._add_at(ms, row))
            if not st.has_range():
                menu.addAction(tr("从这一点开始填充音符…"),
                               lambda: self.fillRequested.emit(ms, -1.0))
            menu.addSeparator()
            menu.addAction(tr("全选"), self.selectAllRequested.emit)
            menu.addSeparator()
            menu.addAction(tr("把循环起点设到这里"), lambda: self._set_loop("a", ms))
            menu.addAction(tr("把循环终点设到这里"), lambda: self._set_loop("b", ms))
        menu.exec(self.mapToGlobal(pos))

    # -- 菜单动作
    def _paste_at(self, pos: QPoint) -> None:
        """粘贴到右键点的地方（时间 + 行，整块跟着挪到那一行）。"""
        ms = max(0.0, self.x_to_ms(pos.x()))
        row = self.row_at(pos.y()) if self._rows_top() <= pos.y() < self._rows_bottom() else -1
        self.pasteRequested.emit(ms, row)

    def set_clipboard_state(self, has_clip: bool, *, effects: bool = False) -> None:
        """由主窗口告知剪贴板有没有内容（右键菜单据此决定是否显示"粘贴"）。"""
        self._clipboard_has = bool(has_clip)
        self._clipboard_effects = effects

    def _set_type(self, key: str) -> None:
        notes.set_type(self.doc, key)
        self.notesChanged.emit()
        self.update()

    def _quantize(self) -> None:
        notes.quantize(self.doc, self.snap)
        self.notesChanged.emit()
        self.update()

    def _copy(self) -> None:
        self.copyRequested.emit()

    def _delete_selected(self) -> None:
        self.delete_selected()

    def delete_selected(self) -> None:
        if not self.doc.selection:
            return
        sel = list(self.doc.selection)
        self.doc.remove_notes("删除音符", sel)
        self.doc.clear_selection()
        self.notesChanged.emit()
        self.update()

    def _extend_hold(self, bars: float) -> None:
        notes.extend_hold(self.doc, bars, self._pos_ms)
        self.notesChanged.emit()
        self.update()

    def _add_at(self, ms: float, row: int) -> None:
        clip = self.doc.project.audio_clip_at(ms)
        if clip is None and self.doc.project.audio_clips:
            self.statusMessage.emit(tr("空档不能添加音符"))
            return
        key = self.rows()[row]
        nn = Note(ms, key, row, clip_id=clip.id if clip else "")
        self.doc.add_notes("添加音符", [nn])
        self.doc.set_selection([nn])
        self.notesChanged.emit()
        self.update()

    def _set_loop(self, which: str, ms: float) -> None:
        st = self.doc.state
        st.loop_armed = False
        if which == "a":
            st.loop_a = ms
        else:
            st.loop_b = ms
        if st.loop_b < st.loop_a:
            st.loop_a, st.loop_b = st.loop_b, st.loop_a
        st.loop_on = st.loop_b > st.loop_a
        self.update()

    def _remove_segment(self, idx: int) -> None:
        clip = self.doc.project.clip_by_id(self.doc.state.selected_clip_id)
        if clip is None or clip.kind != "audio":
            clip = self.doc.project.audio_clip_at(self._pos_ms)
        if clip is None or idx <= 0 or idx >= len(clip.timemap.segments):
            return
        tempo.remove(self.doc, clip, idx)
        self.notesChanged.emit()
        self.update()
