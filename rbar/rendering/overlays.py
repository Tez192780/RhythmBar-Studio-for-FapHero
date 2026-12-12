"""分段统计、水印、计数器与进度条。"""

from __future__ import annotations

from bisect import bisect_right
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from .primitives import qc


class OverlayLayer:
    # ------------------------------------------------------- 水印 / Beat 计数
    def _text_rect(self, pos: str, w: float, h: float, size: float) -> tuple[QRectF, int]:
        """按角落名算出文字排版区域与对齐标志。"""
        margin = max(1.0, h * 0.08)
        band = max(2.0, size * 1.5)
        left = str(pos).endswith("left")
        top = str(pos).endswith("top")
        y = margin if top else h - margin - band
        rect = QRectF(margin, y, max(1.0, w - 2 * margin), band)
        flags = int(Qt.AlignLeft if left else Qt.AlignRight) | int(Qt.AlignVCenter)
        return rect, flags

    def _corner_font(self, size: float, *, bold: bool) -> QFont:
        f = QFont()
        f.setPixelSize(max(1, int(round(size))))
        f.setBold(bold)
        return f

    # ------------------------------------------------------------ 统计分段
    def stat_segments(self) -> list:
        segs = self.rs.stat_segments
        # 编辑器切分、载入、撤销会替换列表，删除则会改变长度。
        if self._stat_source is not segs or len(segs) != len(self._stat_order):
            self._stat_source = segs
            self._stat_order = sorted(segs, key=lambda s: s.start_ms)
            self._stat_starts = [seg.start_ms for seg in self._stat_order]
            self._stat_overlap = any(a.end_ms <= a.start_ms or a.end_ms > b.start_ms
                                     for a, b in zip(self._stat_order, self._stat_order[1:]))
        return self._stat_order

    def stat_segment_at(self, t_ms: float) -> tuple[int, object | None]:
        segs = self.stat_segments()
        i = bisect_right(self._stat_starts, t_ms) - 1
        # 旧工程中若分段重叠，仍以最早的匹配项为准。
        for j in range(0 if self._stat_overlap else max(0, i), i + 1):
            seg = segs[j]
            if seg.end_ms <= seg.start_ms or t_ms < seg.end_ms:
                return j, seg
        return -1, None

    def _duration_ms(self) -> float:
        end = max(self.p.media_end_ms(), float(self.p.audio_duration_ms or 0.0))
        end = max(end, self.p.chart.last_end)
        return max(1.0, end)

    def stats(self, t_ms: float) -> dict:
        """统计口径集中在这里，计数显示与进度条共用。"""
        chart = self.p.chart
        total_passed = chart.count_before(t_ms)
        total_all = len(chart)
        idx, seg = self.stat_segment_at(t_ms)
        duration = self._duration_ms()
        if seg is not None:
            st = float(getattr(seg, "start_ms", 0.0))
            en = float(getattr(seg, "end_ms", 0.0))
            seg_all = chart.count_range(st, en if en > st else None)
            seg_passed = total_passed - chart.count_range(float("-inf"), st)
            if en <= st:
                en = duration
            seg_elapsed = max(0.0, float(t_ms) - st)
            seg_span = max(1.0, en - st)
        else:
            st, en = 0.0, duration
            seg_all = total_all
            seg_passed = total_passed
            seg_elapsed = float(t_ms)
            seg_span = duration
        return {
            "total_passed": total_passed,
            "total_all": total_all,
            "seg_index": idx,
            "seg_all": seg_all,
            "seg_passed": seg_passed,
            "seg_elapsed": seg_elapsed,
            "seg_span": seg_span,
            "now": float(t_ms),
            "duration": duration,
        }

    def _count_text(self, t_ms: float, info=None) -> str:
        rs = self.rs
        info = info or self.stats(t_ms)
        label = str(getattr(rs, "beat_counter_label", "BEAT") or "").strip() or "BEAT"
        display = str(getattr(rs, "beat_counter_display", "total") or "total")
        if display == "segment":
            n = info["seg_passed"] if info["seg_index"] >= 0 else info["total_passed"]
            body = f"{label} {n}"
        elif display == "both":
            body = f"{label} {info['seg_passed']} // {info['total_passed']}"
        else:
            if str(getattr(rs, "beat_counter_mode", "notes")) == "beats":
                clip = self.p.audio_clip_at(t_ms)
                if clip is not None:
                    b = clip.timemap.beat(clip.timeline_to_source(t_ms))
                else:
                    b = self.p.chart.timemap.beat(t_ms)
                body = f"{label} {max(0, int(b))}"
            else:
                body = f"{label} {info['total_passed']}"
        if bool(getattr(rs, "beat_counter_show_phase", False)):
            phase = info["seg_index"] + 1 if info["seg_index"] >= 0 else 1
            body = f"Phase {phase}    {body}"
        return body

    def _draw_progress(self, p: QPainter, w: float, h: float, t_ms: float, info=None) -> None:
        rs = self.rs
        if not getattr(rs, "progress_bar", False):
            return
        info = info or self.stats(t_ms)
        mode = str(getattr(rs, "progress_mode", "beats") or "beats")
        if mode == "time":
            frac = info["now"] / info["duration"]
        elif mode == "seg_time":
            frac = info["seg_elapsed"] / info["seg_span"]
        elif mode == "seg_beats":
            frac = info["seg_passed"] / info["seg_all"] if info["seg_all"] else 0.0
        else:
            frac = info["total_passed"] / info["total_all"] if info["total_all"] else 0.0
        frac = max(0.0, min(1.0, float(frac)))

        k = self.content_h(h) / 120.0          # 进度条尺寸按内容缩放
        bw = max(4.0, float(getattr(rs, "progress_w", 400.0)) * k)
        bh = max(2.0, float(getattr(rs, "progress_h", 40.0)) * k)
        cx = w * max(0.0, min(1.0, float(getattr(rs, "progress_x", 0.5))))
        cy = h * max(0.0, min(1.0, float(getattr(rs, "progress_y", 0.88))))
        rect = QRectF(cx - bw * 0.5, cy - bh * 0.5, bw, bh)
        radius = bh * 0.5 if bool(getattr(rs, "progress_round", True)) else 0.0

        p.save()
        p.setOpacity(max(0.0, min(1.0, float(getattr(rs, "progress_opacity", 0.85)))))
        # 填充
        if frac > 0.0005:
            fw = bw * frac
            fill = QRectF(rect.left(), rect.top(), fw, bh)
            path = QPainterPath()
            if radius > 0.5 and fw >= bh:
                path.addRoundedRect(fill, radius, radius)
            else:
                path.addRect(fill)
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(qc(str(getattr(rs, "progress_fill", "#5ad1ff")))))
            p.drawPath(path)
        # 边框
        border_w = max(0.0, float(getattr(rs, "progress_border_w", 0.06)) * bh)
        if border_w > 0.05:
            outline = QPainterPath()
            if radius > 0.5:
                outline.addRoundedRect(rect, radius, radius)
            else:
                outline.addRect(rect)
            pen = QPen(qc(str(getattr(rs, "progress_border_color", "#ffffff")),
                          max(0.0, min(1.0, float(getattr(rs, "progress_border_alpha", 0.8))))),
                       border_w)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawPath(outline)
        p.restore()

    def _draw_overlays(self, p: QPainter, w: float, h: float, t_ms: float) -> None:
        rs = self.rs
        text = str(getattr(rs, "watermark_text", "") or "")
        if text:
            size = max(1.0, float(getattr(rs, "watermark_size", 0.14)) * self.content_h(h))
            rect, flags = self._text_rect(str(getattr(rs, "watermark_pos", "bottom_left")),
                                          w, h, size)
            p.setFont(self._corner_font(size, bold=False))
            p.setPen(qc(str(getattr(rs, "watermark_color", "#ffffff")),
                        max(0.0, min(1.0, float(getattr(rs, "watermark_alpha", 0.55))))))
            p.drawText(rect, flags, text)
        info = None
        if getattr(rs, "beat_counter", False):
            info = self.stats(t_ms)
            body = self._count_text(t_ms, info)
            size = max(1.0, float(getattr(rs, "beat_counter_size", 0.14)) * self.content_h(h))
            font = self._corner_font(size, bold=True)
            p.setFont(font)
            p.setPen(qc(str(getattr(rs, "beat_counter_color", "#ffffff") or "#ffffff"),
                        max(0.0, min(1.0, float(getattr(rs, "beat_counter_alpha", 0.92))))))
            fx = float(getattr(rs, "beat_counter_x", 0.94))
            fy = float(getattr(rs, "beat_counter_y", 0.90))
            cx = w * max(0.0, min(1.0, fx))
            cy = h * max(0.0, min(1.0, fy))
            # 以 (cx, cy) 为锚点：偏右时文字右对齐、偏左时左对齐，垂直居中
            fm = QFontMetricsF(font)
            tw = fm.horizontalAdvance(body)
            x0 = cx - tw if fx >= 0.5 else cx
            baseline = cy + (fm.ascent() - fm.descent()) * 0.5
            p.drawText(QPointF(x0, baseline), body)
        self._draw_progress(p, w, h, t_ms, info)
