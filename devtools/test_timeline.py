"""Exercise the real Qt event dispatch and paint path of the timeline."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from rbar.doc import Doc
from rbar.model import MediaClip, Note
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
