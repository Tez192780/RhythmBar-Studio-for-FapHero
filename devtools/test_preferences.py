"""工程保存、可选样式包及跨启动偏好隔离。"""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
from rbar import stylepack
from rbar.audio import find_ffmpeg, find_ffprobe
from rbar.model import EffectCue, EffectSpec, Note, Project, StatSegment
from rbar.settings import AppSettings, CONFIG_NAME
from rbar.theme import JudgeSegment, NoteStyle
from rbar.ui.mainwindow import MainWindow


class PreferencesTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / '演示工程.v1.rbarproj'
        self.pack = self.path.with_suffix('.rbarstyle')
        env = patch.dict(os.environ, RBAR_CONFIG_DIR=temp.name, HOME=temp.name, USERPROFILE=temp.name)
        env.start()
        self.addCleanup(env.stop)

    def window(self):
        w = MainWindow(AppSettings())
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.shutdown)
        return w

    def test_preferences_across_sessions(self):
        config = self.root / CONFIG_NAME
        transient = dict(volume=.01, rate=.5, show_safe=False, last_dir='old', recent=['personal'],
                         geometry='old', theme={'judge': {'glow': .99}}, export={'fps': 120})
        config.write_text(json.dumps(dict(transient, latency_ms=15, tap_min_ms=125)), encoding='utf8')
        legacy = QSettings(str(self.root / 'settings.ini'), QSettings.IniFormat)
        for k, v in transient.items():
            legacy.setValue(k, v)
        legacy.sync()
        window = self.window()
        s = window.settings
        self.assertEqual((s.latency_ms, s.tap_min_ms), (15, 125))
        self.assertEqual((s.rate, s.volume, s.show_safe), (1.0, .85, True))
        self.assertEqual((s.recent, s.last_dir), ([], str(self.root)))
        self.assertEqual(window.doc.project.to_dict(), Project().to_dict())
        with patch.object(s, 'save', wraps=s.save) as save:
            window.panel_settings.sl_volume.spin.setValue(.4)
            window.cb_rate.setCurrentIndex(0)
            window._toggle_safe(False)
            window.panel_export.sp_fps.setValue(60)
            save.assert_not_called()
        self.assertEqual((s.volume, s.rate, s.show_safe), (.4, .5, False))
        s.language, s.ffmpeg, s.shortcuts, s.check_updates = 'ja', 'custom-ffmpeg', {'tap': 'P'}, False
        s.add_recent(str(self.path))
        self.assertTrue(s.save())
        stored = json.loads(config.read_text('utf8'))
        self.assertFalse(set(transient) & stored.keys())
        legacy.sync()
        self.assertFalse(set(transient) & set(legacy.allKeys()))
        fresh = AppSettings()
        self.assertEqual((fresh.language, fresh.ffmpeg, fresh.shortcuts, fresh.check_updates),
                         ('ja', 'custom-ffmpeg', {'tap': 'P'}, False))
        self.assertEqual((fresh.rate, fresh.volume, fresh.show_safe, fresh.recent), (1.0, .85, True, []))
        window.silent = True
        window.new_project()
        self.assertEqual(window.doc.project.to_dict(), Project().to_dict())

    def test_portable_media_tools(self):
        app_dir = self.root / '解压目录'
        tools = app_dir / 'ffmpeg' / 'bin'
        tools.mkdir(parents=True)
        encoder = tools / 'ffmpeg.exe'
        probe = tools / 'ffprobe.exe'
        encoder.touch()
        probe.touch()
        custom = self.root / 'custom.exe'
        custom.touch()
        with patch.object(sys, 'frozen', True, create=True), patch.object(sys, 'platform', 'win32'), \
                patch.object(sys, 'executable', str(app_dir / 'BeatBar-Studio.exe')):
            self.assertEqual(find_ffmpeg(), str(encoder))
            self.assertEqual(find_ffprobe(), str(probe))
            prefs = AppSettings()
            self.assertEqual(prefs.ffmpeg, str(encoder))
            self.assertEqual(json.loads(Path(prefs.config_path).read_text('utf8'))['ffmpeg'], '')
            prefs.ffmpeg = str(custom)
            self.assertTrue(prefs.save())
            self.assertEqual(AppSettings().ffmpeg, str(custom))
            self.assertEqual(find_ffprobe(str(custom)), str(probe))
            custom.unlink()
            self.assertEqual(AppSettings().ffmpeg, str(encoder))

    def test_renamed_app_imports_legacy_preferences_once(self):
        old = self.root / 'RhythmBarStudio' / CONFIG_NAME
        old.parent.mkdir()
        original = json.dumps(dict(language='ja', volume=.1, shortcuts={'tap': 'P'}))
        old.write_text(original, encoding='utf8')
        registry = QSettings(str(self.root / 'legacy.ini'), QSettings.IniFormat)
        with patch.dict(os.environ, RBAR_CONFIG_DIR='', APPDATA=str(self.root)), \
                patch('rbar.settings.sys.platform', 'win32'), \
                patch('rbar.settings.QSettings', return_value=registry):
            prefs = AppSettings()
            config = self.root / 'BeatBar-Studio' / CONFIG_NAME
            self.assertEqual(Path(prefs.config_path), config)
            self.assertEqual((prefs.language, prefs.shortcuts, prefs.volume), ('ja', {'tap': 'P'}, .85))
            self.assertNotIn('volume', json.loads(config.read_text('utf8')))
            prefs.language = 'en'
            self.assertTrue(prefs.save())
            self.assertEqual(AppSettings().language, 'en')
            self.assertEqual(old.read_text('utf8'), original)

    def test_save_then_import_note_styles(self):
        w = self.window()
        project = w.doc.project
        project.render.watermark_text = 'private'
        project.render.stat_segments = [StatSegment(0, 1500)]
        project.render.judge_ratio = .31
        project.theme.order.reverse()
        project.theme.styles['cyan'].name = 'test note'
        project.theme.judge.glow = .92
        project.theme.segments = [JudgeSegment(0, 800)]
        project.theme.fade.enabled = True
        project.export.fps = 60
        project.effects = [EffectCue(150, [EffectSpec('burst', 420, 1.2)])]
        with patch.object(QFileDialog, 'getSaveFileName', return_value=(str(self.path.with_suffix('')), '')), \
                patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes) as ask:
            self.assertTrue(w.save_project_as())
            ask.assert_called_once()
        self.assertTrue(self.path.is_file())
        self.assertIn(self.pack.name, ask.call_args.args[2])
        stored = json.loads(self.pack.read_text('utf8'))
        self.assertEqual(set(stored['theme']), {'styles', 'order', 'judge', 'segments', 'fade'})
        self.assertEqual(stored['render'], {'judge_ratio': .31})
        self.assertNotIn('private', self.pack.read_text('utf8'))
        self.assertFalse({'chart','effects','export','clips'} & stored.keys())
        saved = Project.load(str(self.path))
        self.assertEqual(saved.effects[0].specs[0].kind, 'burst')
        self.assertEqual(saved.effects[0].specs[0].intensity, 1.2)
        self.assertEqual(saved.render.watermark_text, 'private')
        self.assertEqual(saved.export.fps, 60)
        self.assertFalse(w.doc.dirty)
        target = Project()
        target.theme.plate.alpha = .64
        target.render.watermark_text = 'target'
        target.render.width = 1280
        target.theme.styles['extra'] = NoteStyle(key='extra', name='existing')
        target.theme.order.append('extra')
        target.chart.add(Note(125, type='extra', lane=3))
        w.set_project(target)
        before = target.to_dict()
        with patch.object(QFileDialog, 'getOpenFileName', return_value=(str(self.pack), '')):
            w.import_style_pack()
        self.assertEqual(target.theme.styles['cyan'].name, 'test note')
        self.assertEqual(target.theme.order, project.theme.order + ['extra'])
        self.assertEqual(target.theme.styles['extra'].name, 'existing')
        self.assertEqual(target.theme.judge.glow, .92)
        self.assertEqual(target.theme.segments[0].end_ms, 800)
        self.assertTrue(target.theme.fade.enabled)
        self.assertEqual(target.render.judge_ratio, .31)
        self.assertEqual(target.theme.plate.alpha, .64)
        self.assertEqual((target.render.width, target.render.watermark_text), (1280, 'target'))
        self.assertEqual(target.chart.to_dict(), before['chart'])
        self.assertFalse(target.render.stat_segments)
        w.doc.undo()
        self.assertEqual(target.to_dict(), before)
        w.open_path(str(self.pack))
        self.assertEqual(target.theme.styles['cyan'].name, 'test note')
        self.assertEqual(target.chart.to_dict(), before['chart'])

    def test_decline_failure_and_autosave(self):
        w = self.window()
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.No) as ask:
            self.assertTrue(w._save_to(str(self.path)))
            self.assertFalse(self.pack.exists())
            w.doc.add_notes('add', [Note(500)])
            w._autosave()
            w._store.flush()
            ask.assert_called_once()
            with patch.object(QMessageBox, 'critical'), patch.object(w._store, 'save', side_effect=OSError):
                self.assertFalse(w.save_project())
            ask.assert_called_once()
        self.pack.write_bytes(b'existing')
        with patch.object(QMessageBox, 'question', side_effect=[QMessageBox.Yes, QMessageBox.No]):
            self.assertTrue(w.save_project())
        self.assertEqual(self.pack.read_bytes(), b'existing')
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes), \
                patch.object(QMessageBox, 'critical') as error, patch.object(stylepack, 'save_pack', side_effect=OSError):
            self.assertTrue(w.save_project())
            error.assert_called_once()
        self.assertFalse(w.doc.dirty)
        self.assertEqual(len(Project.load(str(self.path)).chart), 1)
        self.assertEqual(self.pack.read_bytes(), b'existing')


if __name__ == '__main__':
    app = QApplication([])
    unittest.main()
