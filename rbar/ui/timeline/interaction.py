"""按下、拖动、释放与连续绘制手势。"""

from __future__ import annotations

import math
from PySide6.QtCore import QPoint, QRect, Qt
from ...core.clips import ClipMove
from ...core.effects import EffectDrag
from ...i18n import tr, trf
from ...model import Note
from .constants import GUTTER, BPM_H, RULER_H, CLIP_SNAP_PX, fmt_time


class TimelineInteraction:
    def reset_interaction(self):
        self._mode = ""
        self._anchor = self._hover = self._rubber = self._clip_drag = None
        self._effect_drag = None
        self._mouse_ms = None
        self._fx_offset = 0
        self._fx_key = None
        self._painted_notes = []
        self._drag_orig = {}
        self._snap_guide = None

    # ------------------------------------------------------------ 交互
    def _start_range(self, pos: QPoint) -> None:
        """开始框选时间区间（Shift 拖动 / 框选区间模式）。"""
        st = self.doc.state
        t = max(0.0, self.snap(self.x_to_ms(pos.x())))
        st.set_range(t, t)
        self._range_anchor = t
        self._press_pos = pos
        self._mode = "range"
        self.statusMessage.emit(tr("框选区间：拖动确定范围（右键可填充/设为循环）"))
        self.update()

    def _start_paint(self, pos: QPoint, row: int) -> None:
        """放置模式：按下即在该网格点放一个音符，拖动可连续刷。"""
        rows = self.rows()
        if not rows:
            return
        key = rows[row]
        ms = max(0.0, self.snap(self.x_to_ms(pos.x())))
        self._painted_notes = []
        self._paint_row = row
        self._paint_key = key
        self._paint_last = ms
        self._paint_count = 0
        self._paint_anchor = ms
        self._mode = "paint"
        self._paint_add(ms)
        self.notesChanged.emit()

    def _grid_times(self, t_a: float, t_b: float) -> list[float]:
        """两个时间点之间经过的所有网格点（按各音频片段的吸附网格）。"""
        st = self.doc.state
        step = 1.0 / max(1.0, st.snap_divisor or 1.0)
        if not self.doc.project.audio_clips:
            tm = self.doc.project.chart.timemap
            b0, b1 = tm.beat(min(t_a, t_b)), tm.beat(max(t_a, t_b))
            k0 = int(math.floor(b0 / step + 1e-6))
            k1 = int(math.ceil(b1 / step - 1e-6))
            return [tm.ms(k * step) for k in range(k0, k1 + 1)]
        out: list[float] = []
        for clip in self.doc.project.audio_clips:
            lo = max(min(t_a, t_b), clip.offset_ms)
            hi = min(max(t_a, t_b), clip.end_ms())
            if hi <= lo:
                continue
            tm = clip.timemap
            b0 = tm.beat(clip.timeline_to_source(lo))
            b1 = tm.beat(clip.timeline_to_source(hi))
            k0 = int(math.floor(b0 / step + 1e-6))
            k1 = int(math.ceil(b1 / step - 1e-6))
            if k1 - k0 > 2000:
                k1 = k0 + 2000
            out.extend(clip.source_to_timeline(tm.ms(k * step))
                       for k in range(k0, k1 + 1))
        return sorted(out)

    def _paint_add(self, ms: float) -> None:
        chart = self.doc.project.chart
        clip = self.doc.project.audio_clip_at(ms)
        if clip is None and self.doc.project.audio_clips:
            return
        tol = max(6.0, 4.0 / max(1e-6, self.doc.state.px_per_ms))
        if self._paint_count > 2000:
            return
        if chart.find_at(ms, self._paint_row, tol) is not None:
            return
        note = Note(max(0.0, ms), self._paint_key, self._paint_row, clip_id=clip.id if clip else "")
        self._painted_notes.append(chart.add(note))
        self._paint_count += 1

    def _select_clip(self, clip) -> None:
        st = self.doc.state
        cid = clip.id if clip is not None else ""
        if st.selected_clip_id == cid:
            self.update()
            return
        st.selected_clip_id = cid
        self.doc.clear_selection()
        self.clipSelected.emit(cid)
        self._bg = None
        self.update()

    def _begin_clip_drag(self, clip, pos: QPoint) -> None:
        self._select_clip(clip)
        self.clipMoveStarted.emit()
        self.doc.begin(include_clips=True)
        self._mode = "clip"
        self._press_pos = pos
        self._press_ms = self.x_to_ms(pos.x())
        self._clip_drag = ClipMove(self.doc.project, clip)
        self._snap_guide = None
        self.update()

    def _clip_snap(self, raw_delta: float, group) -> tuple[float, float | None]:
        st = self.doc.state
        if not st.snap_on:
            return raw_delta, None
        threshold = CLIP_SNAP_PX / max(1e-6, st.px_per_ms)
        gids = {c.id for c in group}
        targets = [0.0, self._pos_ms]
        for c in self.doc.project.clips:
            if c.id in gids:
                continue
            targets.extend([c.offset_ms, c.end_ms()])
        best_d = raw_delta
        best_gap = threshold + 1.0
        best_target = None
        for c in group:
            orig = self._clip_drag.orig[c.id]
            for edge in (orig, orig + c.duration_ms):
                for tgt in targets:
                    d = tgt - edge
                    gap = abs(d - raw_delta)
                    if gap < best_gap:
                        best_gap = gap
                        best_d = d
                        best_target = tgt
        return best_d, best_target

    def _move_clip_drag(self, pos: QPoint, modifiers) -> None:
        d = self._clip_drag
        if not d:
            return
        raw = self.x_to_ms(pos.x()) - self._press_ms
        group = d.group
        min_orig = min(d.orig.values())
        raw = max(-min_orig, raw)
        if modifiers & Qt.AltModifier:
            delta, guide = raw, None
        else:
            delta, guide = self._clip_snap(raw, group)
            delta = max(-min_orig, delta)
        previous = d.last
        if not d.try_move(delta):
            self.statusMessage.emit(tr("片段重叠：换个位置（按住 Alt 可临时关吸附）"))
            self._snap_guide = None
            self.update()
            return
        if d.last != previous:
            self.notesChanged.emit()
            self._bg = None
            self.update()
        self._snap_guide = guide
        self.statusMessage.emit(
            trf("移动片段：{a} → {b}", a=fmt_time(d.orig[d.clip.id]),
                b=fmt_time(d.clip.offset_ms)))

    def _finish_clip_drag(self) -> None:
        d = self._clip_drag
        self._clip_drag = None
        self._mode = ""
        self._snap_guide = None
        if not d:
            return
        if abs(d.last) > 1e-9:
            self.doc.commit("移动片段")
            self.clipMoved.emit()
        else:
            self.doc.cancel()
        self.update()

    def mousePressEvent(self, ev) -> None:  # noqa: N802
        pos = ev.position().toPoint()
        st = self.doc.state
        self.setFocus(Qt.MouseFocusReason)
        self._mouse_ms = max(0.0, self.x_to_ms(pos.x()))
        if ev.button() == Qt.MiddleButton:
            self._mode = "pan"
            self._press_pos = pos
            self._press_ms = st.view_t0
            self.setCursor(Qt.ClosedHandCursor)
            return
        if not self.is_fx_row(pos.y()) and st.selected_effect >= 0:
            st.select_effects(())
            self.effectSelected.emit(-1)
        if ev.button() == Qt.RightButton:
            self._open_context_menu(pos)
            return
        clip = self._clip_at_pos(pos)
        if ev.button() == Qt.LeftButton and clip is not None:
            if st.tool == "range" or (ev.modifiers() & Qt.ShiftModifier):
                self._select_clip(clip)
                self._start_range(pos)
            else:
                self._begin_clip_drag(clip, pos)
            return
        if pos.y() < BPM_H:
            ms = max(0.0, self.x_to_ms(pos.x()))
            c = self.doc.project.audio_clip_at(ms)
            if c is not None:
                self._select_clip(c)
            self.seekRequested.emit(ms)
            return
        if self.is_fx_row(pos.y()):
            # 空白处单击定位，拖动框选。Shift 可以从已有色条上开始框选。
            if pos.x() < GUTTER:
                return
            if ev.button() == Qt.LeftButton:
                idx, spec_index, part = self._fx_target(pos)
                resize = part == "tail"
                self.doc.clear_selection()
                self._press_pos = pos
                if idx < 0 or ev.modifiers() & Qt.ShiftModifier:
                    st.select_effects(())
                    self._mode = "fx_rubber"
                    self._rubber = QRect(pos, pos)
                else:
                    st.select_effects([(idx, spec_index)])
                    self.effectDragStarted.emit()
                    self._mode = "effect"
                    self._effect_drag = EffectDrag(self.doc, resize, single=part == "body")
                    self.setCursor(Qt.SizeHorCursor if resize else Qt.ClosedHandCursor)
                    self.seekRequested.emit(self._effect_drag.start)
                self.effectSelected.emit(st.selected_effect)
                self.update()
            return
        if pos.y() < BPM_H + RULER_H or pos.y() >= self._rows_bottom():
            # 标尺 / 空档 / 波形 / 频谱：移动当前时间或框选；点空档取消片段选择
            if ev.button() == Qt.LeftButton and pos.y() >= self._rows_bottom():
                self._select_clip(None)
            if st.tool == "range" or (ev.modifiers() & Qt.ShiftModifier):
                self._start_range(pos)
            else:
                self._mode = "scrub"
                self.seekRequested.emit(max(0.0, self.x_to_ms(pos.x())))
            return

        row = self.row_at(pos.y())
        st.current_lane = row
        self.rowChanged.emit(row)

        tail = self._tail_at(pos)
        if tail is not None:
            self._mode = "tail"
            self.doc.begin_notes([tail])
            self._anchor = tail
            self.doc.set_selection([tail])
            return

        note = self._note_at(pos)
        if note is not None:
            owner = self._note_owner(note)
            if owner is not None and owner.id != st.selected_clip_id:
                st.selected_clip_id = owner.id
                self.clipSelected.emit(owner.id)
                self._bg = None
        if note is None:
            if st.tool == "draw":
                self._start_paint(pos, row)
            elif st.tool == "range":
                self._start_range(pos)
            else:
                # 选择模式：空白处直接拖出框选
                self._mode = "rubber"
                self._press_pos = pos
                self._rubber = QRect(pos, pos)
            self.update()
            return

        self._mode = "drag"
        self._anchor = note
        self._press_pos = pos
        self._press_ms = self.x_to_ms(pos.x())
        if ev.modifiers() & Qt.ControlModifier:
            if note in self.doc.selection:
                self.doc.selection.discard(note)
                self.doc.selectionChanged.emit()
            else:
                self.doc.add_to_selection([note])
        elif note not in self.doc.selection:
            self.doc.set_selection([note])
        self._drag_orig = {id(n): (n.t, n.lane, n.dur) for n in self.doc.selection}
        self.doc.begin_notes(self.doc.selection)
        self.update()

    def _move_effect(self, pos, modifiers):
        drag = self._effect_drag
        dx = pos.x() - self._press_pos.x()
        delta = dx / self.doc.state.px_per_ms
        snap = None if modifiers & Qt.AltModifier else self.snap
        if drag.update(delta, snap):
            cue = drag.cue
            self.statusMessage.emit(f"{tr(drag.spec.label())}   ·   {fmt_time(cue.t)}   ·   {drag.spec.dur_ms:.0f} ms")
            self.effectPreviewChanged.emit()
            self.update()

    def mouseMoveEvent(self, ev) -> None:  # noqa: N802
        pos = ev.position().toPoint()
        self._mouse_ms = max(0.0, self.x_to_ms(pos.x()))
        self._mouse_row = (self.row_at(pos.y())
                           if self._rows_top() <= pos.y() < self._rows_bottom() else -1)
        st = self.doc.state
        if self._mode == "effect":
            self._move_effect(pos, ev.modifiers())
            return
        if self._mode == "clip" and self._clip_drag:
            self._move_clip_drag(pos, ev.modifiers())
            return
        if self._mode == "pan":
            st.view_t0 = self._press_ms - (pos.x() - self._press_pos.x()) / max(1e-6, st.px_per_ms)
            self.update()
            return
        if self._mode == "scrub":
            self.seekRequested.emit(max(0.0, self.x_to_ms(pos.x())))
            return
        if self._mode == "range":
            st.set_range(self._range_anchor, max(0.0, self.snap(self.x_to_ms(pos.x()))))
            self.statusMessage.emit(
                trf("区间 {a} → {b}（{dur:.3f}s）",
                    a=fmt_time(st.sel_t0), b=fmt_time(st.sel_t1),
                    dur=(st.sel_t1 - st.sel_t0) / 1000.0))
            self.update()
            return
        if self._mode == "paint":
            ms = max(0.0, self.snap(self.x_to_ms(pos.x())))
            for t in self._grid_times(self._paint_last, ms):
                self._paint_add(t)
            self._paint_last = ms
            self.statusMessage.emit(trf("放置音符：已放 {n} 个", n=self._paint_count))
            self.notesChanged.emit()
            self.update()
            return
        if self._mode == "bpm":
            # 旧版直接拖顶部 BPM 段；现在 BPM 按片段独立，统一在右侧表格编辑
            return
        if self._mode == "tail" and self._anchor is not None:
            ms = max(self._anchor.t, self.snap(max(0.0, self.x_to_ms(pos.x()))))
            self._anchor.dur = ms - self._anchor.t
            self.doc.project.chart.refresh_bounds()
            self.notesChanged.emit()
            self.update()
            return
        if self._mode in ("rubber", "fx_rubber") and self._rubber is not None:
            self._rubber = QRect(self._press_pos, pos).normalized()
            if self._mode == "fx_rubber":
                st.select_effects(self._effects_in_rect(self._rubber))
            self.update()
            return
        if self._mode == "drag" and self._anchor is not None:
            delta = self.x_to_ms(pos.x()) - self._press_ms
            anchor_orig = self._drag_orig.get(id(self._anchor))
            if anchor_orig is None:
                return
            new_t = self.snap(max(0.0, anchor_orig[0] + delta))
            d_ms = new_t - anchor_orig[0]
            d_row = self.row_at(pos.y()) - self.row_at(self._press_pos.y()) if len(self.rows()) > 1 else 0
            for n in self.doc.selection:
                o = self._drag_orig.get(id(n))
                if o is None:
                    continue
                n.t = max(0.0, o[0] + d_ms)
                n.lane = max(0, min(len(self.rows()) - 1, o[1] + d_row))
                n.type = self.rows()[n.lane]
            self.statusMessage.emit(f"{fmt_time(self._anchor.t)}   Δ{d_ms:+.0f}ms")
            self.doc.project.chart.sort()
            self.notesChanged.emit()
            self.update()
            return

        # 悬停
        if self.is_fx_row(pos.y()):
            idx, spec_index, part = self._fx_target(pos)
            self.setCursor(Qt.SizeHorCursor if part == "tail" else Qt.OpenHandCursor if idx >= 0 else Qt.ArrowCursor)
            if idx >= 0:
                spec = self.doc.project.effects[idx].specs[spec_index]
                self.statusMessage.emit(f"{tr(spec.label())}   ·   {spec.dur_ms:.0f} ms")
            return
        n = self._note_at(pos)
        bpm = self._bpm_at(pos) if pos.y() <= BPM_H else -1
        if n is not self._hover or bpm != self._hover_bpm:
            self._hover = n
            self._hover_bpm = bpm
            self.update()
        if self._tail_at(pos) is not None:
            self.setCursor(Qt.SizeHorCursor)
        elif n is not None:
            self.setCursor(Qt.PointingHandCursor)
        elif self.doc.state.tool == "draw" and pos.y() >= self._rows_top() and pos.y() < self._rows_bottom():
            self.setCursor(Qt.CrossCursor)       # 放置模式：十字光标
        elif self.doc.state.tool == "range":
            self.setCursor(Qt.SizeHorCursor)     # 框选区间模式
        else:
            self.setCursor(Qt.ArrowCursor)

    def mouseReleaseEvent(self, ev) -> None:  # noqa: N802
        mode = self._mode
        self._mode = ""
        self.setCursor(Qt.ArrowCursor)
        if mode == "effect":
            self._move_effect(ev.position().toPoint(), ev.modifiers())
            drag, self._effect_drag = self._effect_drag, None
            drag.finish()
            return
        if mode == "clip":
            self._finish_clip_drag()
            return
        if mode == "fx_rubber":
            end = ev.position().toPoint()
            self._rubber = None
            if (end - self._press_pos).manhattanLength() < 4:
                self.doc.state.select_effects(())
                self.seekRequested.emit(max(0.0, self.x_to_ms(end.x())))
            else:
                rect = QRect(self._press_pos, end).normalized()
                self.doc.state.select_effects(self._effects_in_rect(rect))
            self.effectSelected.emit(self.doc.state.selected_effect)
            self.update()
            return
        if mode == "rubber" and self._rubber is not None:
            r = self._rubber
            picked = []
            for n in self.doc.project.chart.in_range(self.x_to_ms(r.left()), self.x_to_ms(r.right())):
                if not self._note_visible(n):
                    continue
                y = self.row_y(n.lane) + self._row_h() * 0.5
                if r.top() - 8 <= y <= r.bottom() + 8:
                    picked.append(n)
            if ev.modifiers() & Qt.ShiftModifier:
                self.doc.add_to_selection(picked)
            else:
                self.doc.set_selection(picked)
            self._rubber = None
            self.update()
            return
        if mode == "range":
            st = self.doc.state
            if not st.has_range():
                # 没拖出长度：当作单击（定位当前时间 / 清除区间）
                t = st.sel_t0
                st.clear_range()
                self.seekRequested.emit(max(0.0, t))
                self.statusMessage.emit(trf("定位到 {t}", t=fmt_time(t)))
            else:
                self.statusMessage.emit(trf(
                    "已框选区间 {a} → {b}　右键可「在区间填充音符」",
                    a=fmt_time(st.sel_t0), b=fmt_time(st.sel_t1)))
            self.update()
            return
        if mode == "paint":
            self.doc.record_added("放置音符", self._painted_notes)
            self._painted_notes.clear()
            self.statusMessage.emit(trf("已放置 {n} 个音符", n=self._paint_count))
            self._paint_count = 0
            self.notesChanged.emit()
            self.update()
            return
        if mode in ("drag", "tail", "bpm"):
            self.doc.commit("移动音符" if mode == "drag" else ("调整长条" if mode == "tail" else "调整 BPM 段"))
            self._anchor = None
            self.notesChanged.emit()
            self.update()

    def mouseDoubleClickEvent(self, ev) -> None:  # noqa: N802
        pos = ev.position().toPoint()
        if pos.y() <= BPM_H:
            idx = self._bpm_at(pos)
            if idx >= 0:
                self.bpmEditRequested.emit(idx)
            return
        if self.is_fx_row(pos.y()) and pos.x() >= GUTTER:
            idx, spec_index, _ = self._fx_target(pos)
            if idx >= 0:
                self.doc.state.select_effects([(idx, spec_index)])
                self.effectSelected.emit(idx)
            else:
                self.effectCreateRequested.emit(max(0.0, self.snap(self.x_to_ms(pos.x()))))
            return
        n = self._note_at(pos)
        if n is not None:
            self.doc.set_selection([n])
            self._open_context_menu(pos)

    def wheelEvent(self, ev) -> None:  # noqa: N802
        delta = ev.angleDelta().y()
        mods = ev.modifiers()
        if (not mods and self.is_fx_row(ev.position().y())
                and len(self._fx_lanes()) > self._fx_capacity()):
            last = len(self._fx_lanes()) - self._fx_capacity()
            self._fx_offset = max(0, min(last, self._fx_offset + (-1 if delta > 0 else 1)))
            self.update()
        elif mods & Qt.ControlModifier or mods & Qt.AltModifier:
            self.zoom_at(ev.position().x(), 1.18 if delta > 0 else 1 / 1.18)
        elif mods & Qt.ShiftModifier:
            self.scroll_by(-delta / 120.0 * 120.0 / max(1e-6, self.doc.state.px_per_ms))
        else:
            self.scroll_by(-delta / 120.0 * 60.0 / max(1e-6, self.doc.state.px_per_ms))
        ev.accept()
