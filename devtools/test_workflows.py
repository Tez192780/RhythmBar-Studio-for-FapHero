"""Offscreen integration tests: asynchronous ownership, editing, settings and file recovery."""
import os
import sys
import tempfile
import threading
import time
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox
import numpy as np
from rbar import shortcuts
from rbar.audio import find_ffmpeg, resample_pcm, peaks
from rbar.model import MediaClip, Note, Project
from rbar.settings import AppSettings
from rbar.ui.mainwindow import MainWindow


def wait_for(predicate, limit=12):
    until = time.monotonic() + limit
    while not predicate():
        if time.monotonic() >= until:
            raise AssertionError('timeout waiting for async task')
        app.processEvents()
        time.sleep(.005)
    app.processEvents()


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        env = patch.dict(os.environ, RBAR_CONFIG_DIR=temp.name, USERPROFILE=temp.name, HOME=temp.name)
        env.start()
        self.addCleanup(env.stop)
        self.win = w = MainWindow(AppSettings())
        w.silent = True
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.shutdown)
        w.a_spec.setChecked(False)

    def test_project_switch(self):
        w = self.win
        path = self.root / 'delayed.wav'
        path.touch()
        entered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)

        def late(*args, **kwargs):
            entered.set()
            release.wait(4)
            return np.zeros((48000, 2), np.float32), 48000, None, None

        with patch.object(w.media, 'decode', side_effect=late):
            w.import_media(str(path), 'replace')
            self.assertTrue(entered.wait(2))
            current = Project()
            current.clips.append(MediaClip(path='b.wav', duration_ms=3000))
            w.set_project(current)
            release.set()
            wait_for(lambda: not w.media.children())
            self.assertEqual([c.path for c in current.clips], ['b.wav'])
            self.assertNotIn(str(path), w.media.sources)
            self.assertFalse(w.doc.dirty)

    def test_restore_and_insert(self):
        w = self.win
        path = str(self.root / 'sample.mp4')
        subprocess.run([find_ffmpeg(), '-v', 'error', '-f', 'lavfi', '-i', 'color=size=160x90:rate=12',
                        '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000', '-t', '2', path], check=True)
        p = Project()
        for kind in ('audio', 'video'):
            for i in (0, 1000):
                p.clips.append(MediaClip(path=path, kind=kind, has_audio=kind=='audio',
                                         offset_ms=i, duration_ms=1000, src_start_ms=i))
        p.chart.add(Note(1500, clip_id=p.clips[1].id))
        with patch.object(w.media, 'decode', wraps=w.media.decode) as worker:
            w.set_project(p)
            wait_for(lambda: not w.media.restoring and not w.media.mix_task and not w.engine._pcm_task)
            self.assertEqual(worker.call_count, 1)
        self.assertEqual(len(w.engine._pcm), 96000)
        self.assertEqual(w.media.films[path].count, 24)
        w.refvideo.t_ms = 1250
        self.assertEqual(w.refvideo._active()[0], p.clips[3])
        w.engine.set_rate(.75)
        w.engine.set_rate(.5)
        wait_for(lambda: w.engine._pcm_task is None)
        self.assertEqual(len(w.engine._pcm), 192000)
        data = (np.zeros((48000, 2), np.float32), 48000, None, None)
        w._media_ready('insert.wav', 'insert', data, 1000)
        self.assertEqual(p.chart.notes[0].t, 2500)
        self.assertEqual(p.clips[1].offset_ms, 2000)
        w.doc.undo()
        self.assertEqual(p.chart.notes[0].t, 1500)
        self.assertEqual(p.audio_path, path)
        w._media_ready('bad.wav', 'insert', data, 500)
        self.assertEqual(len(p.clips), 4)
        w._media_ready('new.wav', 'replace', data, 0)
        self.assertEqual(p.chart.notes[0].clip_id, '')
        w.doc.undo()
        self.assertIsNotNone(p.clip_by_id(p.chart.notes[0].clip_id))
        wait_for(lambda: not w.media.mix_task and not w.engine._pcm_task)

    def test_bpm_out_of_order(self):
        w = self.win
        p = w.doc.project
        w.media.sources = {k: (np.full((4800, 2), i, np.float32), 48000) for i, k in enumerate('ab')}
        p.clips = [MediaClip(path=k, offset_ms=i*100, duration_ms=100) for i, k in enumerate('ab')]
        event = threading.Event()
        self.addCleanup(event.set)
        def estimate(seg, sr):
            if seg[0, 0] == 0:
                event.wait(5)
                return 130, 1
            return 160, 1
        with patch('rbar.services.media.estimate_bpm', side_effect=estimate), patch('rbar.services.media.estimate_offset', return_value=0):
            for clip in p.clips:
                w.doc.state.selected_clip_id = clip.id
                w.auto_bpm()
            wait_for(lambda: p.clips[1].timemap.bpm_at(0) == 160)
            event.set()
            wait_for(lambda: not w.media.bpm_requests)
        self.assertEqual([c.timemap.bpm_at(0) for c in p.clips], [130, 160])

    def test_effect_stats_shortcuts(self):
        w = self.win
        p = Project()
        p.render.watermark_text = 'project B'
        p.render.progress_bar = True
        w.set_project(p)
        self.assertEqual(w.panel_stats.ed_wm.text(), 'project B')
        self.assertTrue(w.panel_stats.chk_prog.isChecked())
        panel = w.panel_effect
        panel.create(500)
        w.doc.mark_clean()
        panel.sp_t.setValue(750)
        panel.sp_t.editingFinished.emit()
        self.assertEqual(p.effects[0].t, 750)
        w.doc.undo()
        self.assertEqual(p.effects[0].t, 500)
        self.assertFalse(w.doc.dirty)
        spec = p.effects[0].specs[0]
        start = spec.dur_ms
        panel._set_spec(spec, 'dur_ms', 502)
        panel._set_spec(spec, 'dur_ms', 503)
        panel._end_edit()
        w.doc.undo()
        self.assertEqual(p.effects[0].specs[0].dur_ms, start)
        self.assertFalse(shortcuts.conflicts(shortcuts.DEFAULTS))
        self.assertTrue(w._actions['a_quit'].shortcut().isEmpty())
        self.assertEqual(w._actions['a_quant'].shortcut().toString(), 'Ctrl+Q')
        w.settings.shortcuts = {'play': '', 'a_copy': ''}
        w.settings.save()
        s = shortcuts.resolve(AppSettings().shortcuts)
        self.assertEqual((s['play'],s['a_copy']), ('',''))
        w.show()
        w.activateWindow()
        w.timeline.setFocus()
        QTest.qWait(80)
        n = p.chart.add(Note(125))
        w.doc.set_selection([n])
        QTest.keyClick(w.timeline, Qt.Key_Right, Qt.ControlModifier)
        self.assertEqual(n.t, 175)
        QTest.keyClick(w.timeline, Qt.Key_Q, Qt.ControlModifier)
        self.assertTrue(w.isVisible())
        self.assertEqual(n.t, 125)
        w.hide()

    def test_save_recover(self):
        w = self.win
        path = str(self.root / 'test.rbarproj')
        self.assertTrue(w._save_to(path))
        w.doc.add_notes('add', [Note(100)])
        w._autosave()
        w.doc.add_notes('add', [Note(200)])
        self.assertTrue(w.save_project())
        self.assertFalse(Path(w._store.autosave_path(path)).exists())
        self.assertEqual(len(Project.load(path).chart), 2)
        with patch('rbar.storage.os.replace', side_effect=PermissionError), patch.object(QMessageBox, 'critical'):
            self.assertFalse(w._save_to(str(self.root / 'different.rbarproj')))
        self.assertEqual(w.doc.project.path, path)
        w.doc.add_notes('add', [Note(300)])
        w._autosave()
        w._store.flush()
        os.utime(path, (1000, 1000))
        w.set_project(Project())
        w.silent = False
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
            w.open_path(path)
        self.assertTrue(w.doc.dirty)
        self.assertEqual(len(w.doc.project.chart), 3)
        self.assertEqual(len(Project.load(path).chart), 2)

    def test_score(self):
        w = self.win
        panel = w.panel_score
        notes = [Note(i*500) for i in range(201)]
        w.doc.add_notes('add', notes)
        panel.score_current()
        w.doc.set_selection(notes)
        def redistribute():
            for i, note in enumerate(notes):
                note.t = 40000 + i * 100
        w.doc.change_notes('move', redistribute)
        self.assertTrue(panel._stale)
        path = self.root / 'test.csv'
        path.write_text('#total: 30\nstart,end,beats\n0,10,25\n', 'utf8')
        panel._files = [str(path), str(path)]
        panel.batch_table()
        wait_for(lambda: not panel._busy)
        self.assertEqual(len(panel._last_rows), 2)
        w.doc.undo()
        self.assertFalse(panel._stale)

    def test_async_export(self):
        w = self.win
        ex = w.doc.project.export
        ex.fmt, ex.width, ex.height, ex.fps, ex.supersample = 'mov_qtrle', 320, 48, 10, 1
        ex.range_mode, ex.t_end = 'custom', 800
        ex.output = str(self.root / 'first.mov')
        w.export_dialog()
        ex.fmt = 'invalid'
        wait_for(lambda: w._export_task is None)
        self.assertGreater(Path(ex.output).stat().st_size, 0)
        self.assertIsNone(QApplication.overrideCursor())

    def test_segment_split_twice(self):
        w = self.win
        for panel, control, action in ((w.panel_stats, 'sp_stat_time', 'stat_split'),
                                       (w.panel_style, 'sp_segtime', 'seg_split')):
            getattr(panel, control).setValue(2000)
            getattr(panel, action)()
            before = w.doc.project.to_dict()
            getattr(panel, control).setValue(1000)
            getattr(panel, action)()
            w.doc.undo()
            self.assertEqual(w.doc.project.to_dict(), before)

    def test_single_source_cache(self):
        w = self.win
        samples = np.zeros((96000, 2), np.float32)
        w.a_spec.setChecked(True)
        w._media_ready('audio.wav', 'replace', (samples, 48000, None, None), 0)
        wait_for(lambda: not w.media.mix_task and not w.media.spec_task and not w.engine._pcm_task)
        self.assertTrue(np.shares_memory(samples, w.engine.samples))
        self.assertIsNotNone(w.spec)
        old_spec = w.spec
        old_peak = next(iter(w.media.peaks.values()))
        w.doc.project.clips[0].offset_ms = 10
        w._rebuild_media()
        wait_for(lambda: not w.media.mix_task and not w.media.spec_task and not w.engine._pcm_task)
        self.assertIs(old_spec, w.spec)
        self.assertIs(old_peak, next(iter(w.media.peaks.values())))
        self.assertEqual(len(w.engine._pcm), 96480)
        old_id = w.engine._play_id
        w.set_project(Project())
        w.engine.duration_ms = 5000
        w.engine._on_worker_finished(old_id)
        self.assertEqual(w.position_ms, 0)

    def test_minimal_refresh(self):
        w = self.win
        with patch.object(w.panel_stats, 'refresh') as stats, patch.object(w, '_push_beats') as beats:
            w.doc.add_notes('insert', [Note(1000)])
            w.doc.touch('外观')
            stats.assert_not_called()
            beats.assert_not_called()

    def test_precise_frame_switch(self):
        from rbar.video import Filmstrip
        widget = self.win.refvideo
        entered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        def delayed(*args):
            entered.set()
            release.wait(3)
            return np.zeros((1, 1, 4), np.uint8), 1, 1
        film = Filmstrip('a.mp4', np.zeros(1), np.zeros((1,1,1,4), np.uint8), 1, 1, 100)
        widget.set_clips([(MediaClip(path='a.mp4', kind='video', duration_ms=1000), film)])
        with patch('rbar.video.decode_frame', side_effect=delayed):
            widget._want_precise()
            self.assertTrue(entered.wait(2))
            task = widget._task
            widget.set_clips([])
            release.set()
            task.wait(3)
            QTest.qWait(50)
        self.assertFalse(widget._precise)
        self.assertFalse(widget._busy)

    def test_style_does_not_replace_defaults(self):
        from rbar.stylepack import save_pack
        w = self.win
        original = Path(w.settings.config_path).read_bytes()
        p = Project()
        p.theme.judge.glow = .92
        p.render.watermark_text = 'imported'
        path = save_pack(p.theme, p.render, str(self.root / 'style'))
        with patch('rbar.ui.mainwindow.QFileDialog.getOpenFileName', return_value=(path, '')):
            w.import_style_pack()
        self.assertEqual(w.panel_stats.ed_wm.text(), 'imported')
        self.assertEqual(original, Path(w.settings.config_path).read_bytes())
        w.doc.undo()
        self.assertNotEqual(w.panel_stats.ed_wm.text(), 'imported')

    def test_pcm(self):
        samples = np.random.default_rng(10).uniform(-1,1,(5000, 2)).astype(np.float32)
        for rate in (.25, .666, 1, 1.5, 2):
            idx = np.arange(int(len(samples)/rate))*float(rate)
            a = idx.astype(int)
            b = np.minimum(a+1, len(samples)-1)
            f = (idx-a)[:, None]
            want = (samples[a]*(1-f) + samples[b]*f).astype(np.float32)
            np.testing.assert_array_equal(resample_pcm(samples, rate, block=317), (want*32767).astype(np.int16))
        self.assertEqual(len(peaks(samples, 500)), 500)


if __name__ == '__main__':
    app = QApplication([])
    unittest.main()
