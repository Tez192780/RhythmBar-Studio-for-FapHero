"""Color editor interactions, timeline paints and in-place effect changes."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QDialog
from rbar import stylepack
from rbar.exporter import render_frame_image
from rbar.model import EffectCue, EffectSpec, Note, Project
from rbar.render import BarRenderer
from rbar.rendering.colors import Paint, parse_paint
from rbar.ui.color_picker import ColorButton, ColorDialog
from rbar.ui.mainwindow import MainWindow


LINEAR = Paint('linear', ((0, '#ff0000'), (500, '#00ff00'), (1000, '#0000ff')))
RGB = Paint('rgb', ((0, '#ff0000'),), seconds=4, span=0)


class ColorTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, RBAR_CONFIG_DIR=tmp.name)
        env.start()
        self.addCleanup(env.stop)

    def test_picker(self):
        picker = ColorDialog('#3fd2ea')
        self.addCleanup(picker.close)
        picker.show()
        picker.hex.selectAll()
        QTest.keyClicks(picker.hex, '#aabbcc')
        self.assertEqual(picker.paint.encode(), '#aabbcc')
        picker.modes['linear'].click()
        app.processEvents()
        bar = picker.stops
        QTest.mouseClick(bar, Qt.LeftButton, pos=QPoint(bar.width() // 2, 15))
        self.assertEqual(len(picker.paint.stops), 3)
        picker.position.setValue(36.2)
        picker.alpha.setValue(50)
        self.assertEqual(picker.paint.stops[1][0], 362)
        self.assertEqual(QColor(picker.paint.stops[1][1]).alpha(), 128)
        picker.seconds.setValue(2.5)
        picker.reverse.setChecked(True)
        picker.angle.setValue(45)
        picker.phase.setValue(30)
        edited = picker.paint
        picker.save_color.click()
        app.processEvents()
        other = ColorDialog('#fff')
        self.addCleanup(other.close)
        other.saved_row.itemAt(0).widget().click()
        self.assertEqual(other.paint, edited)
        picker.modes['rgb'].click()
        picker.modes['linear'].click()
        self.assertEqual(picker.paint, edited)
        picker.remove_stop.click()
        self.assertEqual(len(picker.paint.stops), 2)
        picker.before.click()
        self.assertEqual(picker.paint, picker.original)
        button = ColorButton('#123456')
        changes = []
        button.colorChanged.connect(changes.append)
        with patch.object(ColorDialog, 'exec', lambda d: d._load(edited) or QDialog.Rejected):
            button.click()
        self.assertEqual(button.color(), '#123456')
        self.assertEqual(changes, [])
        with patch.object(ColorDialog, 'exec', lambda d: d._load(edited) or QDialog.Accepted):
            button.click()
        self.assertEqual(changes, [edited.encode()])

    def test_effect_change(self):
        window = MainWindow()
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.shutdown)
        panel = window.panel_effect
        panel.create(1050)
        doc = window.doc
        cue = doc.project.effects[0]
        cue.specs = [EffectSpec('flash', 743, .3, RGB.encode()), EffectSpec('stripe', 500, .8)]
        panel.refresh()
        before = cue.to_dict()
        combo = panel.spec_box.itemAt(0).widget().findChild(QComboBox)
        combo.setCurrentIndex(combo.findData('burst'))
        expected = cue.to_dict()
        self.assertEqual(cue.specs[0].kind, 'burst')
        self.assertEqual(cue.specs[0].color, RGB.encode())
        self.assertEqual((cue.t, cue.specs[0].dur_ms, cue.specs[0].intensity), (1050, 743, .3))
        self.assertEqual(expected['specs'][1], before['specs'][1])
        doc.undo()
        self.assertEqual(doc.project.effects[0].to_dict(), before)
        doc.redo()
        self.assertEqual(doc.project.effects[0].to_dict(), expected)
        window.panel_chart.btn_bg._commit(LINEAR.encode())
        self.assertEqual(doc.project.export.background, 'color')
        self.assertEqual(doc.project.export.bg_color, LINEAR.encode())

    def test_frame_time_and_background(self):
        project = Project()
        project.render.width, project.render.height = 320, 48
        project.theme.plate.mode = 'none'
        project.theme.judge.idle = False
        project.theme.judge.pulse = False
        project.theme.judge.line_alpha = 0
        project.theme.axis.enabled = False
        def frame(t, value):
            return render_frame_image(project, t, 320, 48, background='color', bg_color=value)
        image = frame(0, LINEAR.encode())
        self.assertGreater(image.pixelColor(2, 10).red(), 245)
        self.assertGreater(image.pixelColor(317, 10).blue(), 245)
        self.assertEqual(frame(0, '#80ff0000').pixelColor(0, 0).alpha(), 128)
        self.assertNotEqual(frame(0, RGB.encode()), frame(1000, RGB.encode()))
        self.assertEqual(frame(0, RGB.encode()), frame(4000, RGB.encode()))
        project.theme.plate.mode = 'plate'
        project.theme.plate.color = RGB.encode()
        renderer = BarRenderer(project)
        def preview(t):
            img = QImage(320, 48, QImage.Format_ARGB32_Premultiplied)
            with QPainter(img) as painter:
                renderer.render(painter, 320, 48, t)
            return img.convertToFormat(QImage.Format_ARGB32)
        self.assertNotEqual(preview(0), preview(1000))
        self.assertEqual(preview(0), render_frame_image(project, 0, 320, 48))
        project.theme.plate.mode = 'none'
        project.effects = [EffectCue(0, [EffectSpec('flash', 500, 1, LINEAR.encode())])]
        image = preview(50)
        self.assertGreater(image.pixelColor(4, 6).red(), 230)
        self.assertGreater(image.pixelColor(315, 6).blue(), 230)

    def test_project_and_styles(self):
        project = Project()
        project.chart.add(Note(100, 'cyan', dur=400))
        project.theme.styles['cyan'].color = LINEAR.encode()
        project.theme.judge.idle_color = RGB.encode()
        project.render.progress_fill = RGB.encode()
        project.effects = [EffectCue(0, [EffectSpec('burst', 430, .5, LINEAR.encode())])]
        path = str(self.root / 'test.rbarproj')
        project.save(path)
        loaded = Project.load(path)
        self.assertEqual(loaded.effects[0].specs[0].color, LINEAR.encode())
        for minimal in (True, False):
            pack = stylepack.save_pack(loaded.theme, loaded.render, str(self.root / 'test'), notes_only=minimal)
            theme, render, _ = stylepack.load_pack(pack)
            self.assertEqual(theme.styles['cyan'].color, LINEAR.encode())
            self.assertEqual(theme.judge.idle_color, RGB.encode())
            if not minimal:
                self.assertEqual(render.progress_fill, RGB.encode())
        self.assertEqual(parse_paint('#3fd2ea').encode(), '#3fd2ea')
        for malformed in ['bb1:[]', 'bb1:{', 'bb1:{"kind":"linear","stops":[[0,"#fff"],[0,"#fff"]]}']:
            self.assertEqual(parse_paint(malformed).kind, 'solid')


if __name__ == '__main__':
    app = QApplication([])
    unittest.main()
