"""Exercise the real Qt event dispatch and paint path of the timeline."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from rbar.doc import Doc
from rbar.model import EffectCue, EffectSpec, MediaClip, Note
from rbar.ui.panels import EffectPanel
from rbar.ui.timeline import TimelineWidget, fmt_time


class TimelineTest(unittest.TestCase):
    def setUp(self):
        self.doc = Doc()
        self.widget = TimelineWidget(self.doc)
        self.widget.resize(1000, 500)
        self.widget.show()
        self.addCleanup(self.widget.close)
        self.addCleanup(self.widget.deleteLater)
        self.doc.state.px_per_ms = .25
        app.processEvents()

    def test_draw_drag_and_repaint(self):
        w = self.widget
        self.doc.state.tool = 'draw'
        self.assertEqual(fmt_time(62500), '1:02.500')
        pos = QPoint(round(w.ms_to_x(500)), round(w.row_y(0) + w._row_h() / 2))
        QTest.mouseClick(w, Qt.LeftButton, Qt.NoModifier, pos)
        self.assertEqual(self.doc.project.chart.notes[0].t, 500)
        self.doc.state.tool = 'select'
        end = pos + QPoint(125, 0)
        QTest.mousePress(w, Qt.LeftButton, Qt.NoModifier, pos)
        QTest.mouseMove(w, end)
        QTest.mouseRelease(w, Qt.LeftButton, Qt.NoModifier, end)
        self.assertEqual(self.doc.project.chart.notes[0].t, 1000)
        self.doc.undo()
        self.assertEqual(self.doc.project.chart.notes[0].t, 500)
        self.assertFalse(w.grab().isNull())
        first = w._bg.cacheKey()
        self.doc.state.view_t0 += 100
        w.grab()
        self.assertEqual(first, w._bg.cacheKey())
        self.doc.state.view_t0 += w.BG_MARGIN / .25
        w.grab()
        self.assertNotEqual(first, w._bg.cacheKey())

    def _effect_point(self, ms, y_offset=0):
        w = self.widget
        return QPoint(round(w.ms_to_x(ms)), round(w._fx_top() + w._fx_h() / 2 + y_offset))

    def test_effect_drag_crossing_and_history(self):
        w, d = self.widget, self.doc
        first = EffectCue(500)
        d.project.effects = [first, EffectCue(1000, [EffectSpec('glow', 380, 1.5)])]
        panel = EffectPanel(d)
        w.effectSelected.connect(lambda _: panel.refresh())
        w.effectPreviewChanged.connect(panel.sync)
        start = self._effect_point(500)
        QTest.mouseClick(w, Qt.LeftButton, Qt.NoModifier, start)
        self.assertFalse(d.dirty)
        QTest.mousePress(w, Qt.LeftButton, Qt.NoModifier, start)
        for t in (1500, 250, 1250):
            QTest.mouseMove(w, self._effect_point(t))
            self.assertEqual(first.t, t)
            self.assertIs(d.project.effects[d.state.selected_effect], first)
            self.assertEqual(panel.sp_t.value(), t)
        QTest.mouseRelease(w, Qt.LeftButton, Qt.NoModifier, self._effect_point(1250))
        self.assertEqual(d.history_index(), 1)
        self.assertEqual(d.state.selected_effect, 1)
        self.assertEqual([c.t for c in d.project.effects], [1000, 1250])
        d.undo()
        self.assertEqual(d.state.selected_effect, 0)
        self.assertEqual([c.t for c in d.project.effects], [500, 1000])
        d.redo()
        self.assertEqual(d.state.selected_effect, 1)
        self.assertEqual(d.project.effects[0].specs[0].intensity, 1.5)

    def test_effect_resize_and_reverse(self):
        w, d = self.widget, self.doc
        panel = EffectPanel(d)
        panel.create(1000)
        panel.cb_kind.setCurrentIndex(panel.cb_kind.findData('glow'))
        panel.add_spec()
        cue = d.project.effects[0]
        self.assertEqual([x.intensity for x in cue.specs], [1.0, 1.0])
        w.effectPreviewChanged.connect(panel.sync)
        before = d.history_index()
        QTest.mousePress(w, Qt.LeftButton, Qt.NoModifier, self._effect_point(1380, 9))
        for t in (1760, 900, 1192, 1760):
            QTest.mouseMove(w, self._effect_point(t, 9))
            self.assertEqual(cue.specs[1].dur_ms, max(1, t-1000))
            self.assertEqual(cue.specs[0].dur_ms, 200)
            self.assertEqual(cue.t, 1000)
        self.assertEqual([field.value() for field in panel._duration_fields], [200, 760])
        QTest.mouseRelease(w, Qt.LeftButton, Qt.NoModifier, self._effect_point(1760, 9))
        self.assertEqual(d.history_index(), before + 1)
        d.undo()
        self.assertEqual([x.dur_ms for x in d.project.effects[0].specs], [200, 380])
        d.redo()
        self.assertEqual([x.dur_ms for x in d.project.effects[0].specs], [200, 760])
        panel.create(3000)
        self.assertEqual(panel.cb_kind.currentData(), 'flash')
        self.assertEqual(d.project.effects[-1].specs[0].kind, 'flash')

    def test_effect_body_and_narrow_grip(self):
        w, d = self.widget, self.doc
        d.project.effects = [EffectCue(500)]
        start = self._effect_point(600)
        QTest.mousePress(w, Qt.LeftButton, Qt.NoModifier, start)
        QTest.mouseRelease(w, Qt.LeftButton, Qt.AltModifier, start + QPoint(21, 0))
        self.assertEqual(d.project.effects[0].t, 584)
        self.assertEqual(d.project.effects[0].dur_ms, 200)
        d.state.px_per_ms = .01
        self.assertEqual(w._fx_hit(self._effect_point(584)), (0, False))
        self.assertEqual(w._fx_hit(self._effect_point(784, 10)), (0, True))

    def test_clip_drag(self):
        w = self.widget
        p = self.doc.project
        clip = MediaClip(path='a', duration_ms=1000)
        p.clips.append(clip)
        p.chart.add(Note(300, clip_id=clip.id))
        w.set_clips([(clip, None)])
        start = w._clip_rect(clip).center().toPoint()
        end = start + QPoint(125, 0)
        QTest.mousePress(w, Qt.LeftButton, Qt.NoModifier, start)
        QTest.mouseMove(w, end)
        QTest.mouseRelease(w, Qt.LeftButton, Qt.NoModifier, end)
        self.assertEqual(clip.offset_ms, 500)
        self.assertEqual(p.chart.notes[0].t, 800)
        self.doc.undo()
        self.assertEqual(p.clips[0].offset_ms, 0)
        self.assertEqual(p.chart.notes[0].t, 300)


if __name__ == '__main__':
    app = QApplication([])
    unittest.main()
