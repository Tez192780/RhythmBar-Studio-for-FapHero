"""Regression checks for phase 3 module boundaries and service lifetimes."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from PySide6.QtCore import QThread
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from rbar.audio import AudioEngine, DEFAULT_SR
from rbar.audio.device import _PlaybackWorker
from rbar.model import Project
from rbar.services.export import ExportJob


def wait_for(predicate):
    deadline = time.monotonic() + 5
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError('Timed out waiting for queued Qt event')
        app.processEvents()
        time.sleep(.005)


class ArchitectureTest(unittest.TestCase):
    def test_legacy_imports(self):
        from rbar import audio, model, render, tasks
        from rbar.audio import analysis, decoder, mixer, playback, spectrum, waveform
        from rbar.core.history import UndoStack
        from rbar.rendering import BarRenderer
        from rbar.services.tasks import Task
        from rbar.ui import panels, timeline, widgets
        from rbar.ui.timeline.widget import TimelineWidget
        self.assertIs(model.UndoStack, UndoStack)
        self.assertIs(render.BarRenderer, BarRenderer)
        self.assertIs(tasks.Task, Task)
        self.assertIs(panels.FloatSlider, widgets.FloatSlider)
        self.assertIs(timeline.TimelineWidget, TimelineWidget)
        for module in (analysis, decoder, mixer, playback, spectrum, waveform):
            for name in audio.__all__:
                if hasattr(module, name):
                    self.assertIs(getattr(audio, name), getattr(module, name))

    def test_core_does_not_import_qt_or_ui(self):
        code = '''
import sys
from rbar.core import changes, clips, history, notes, tempo
from rbar.services.projects import ProjectStore
assert not any(k.startswith(('PySide6', 'rbar.ui')) for k in sys.modules)
from rbar.services import export, media, tasks
assert 'rbar.ui' not in sys.modules
'''
        subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT, check=True, timeout=15)

    def test_export_user_cancel_reports_completion(self):
        with tempfile.TemporaryDirectory() as folder:
            project = Project()
            path = Path(folder, 'existing.mov')
            path.write_bytes(b'original')
            project.export.output = str(path)
            job = ExportJob(project, '', 1000)
            results, errors = [], []
            job.done.connect(results.append)
            job.failed.connect(errors.append)
            job.request_stop()
            job.start()
            wait_for(lambda: results or errors)
            self.assertFalse(errors, errors)
            self.assertTrue(results[0].cancelled)
            self.assertEqual(path.read_bytes(), b'original')

    def test_playback_thread_and_eof(self):
        # Replace only the physical sink. PCM preparation, queued calls, seek,
        # QIODevice reads, end-of-stream timer, and thread shutdown are real.
        captured = []

        class Sink:
            def start(self, device):
                captured.append((QThread.currentThread(), bytes(device.readAll())))

            def setVolume(self, volume):
                self.volume = volume

            def stop(self):
                pass

            def state(self):
                return SimpleNamespace(name='IdleState')

            def processedUSecs(self):
                return 0

        def create_sink(worker):
            worker._sink = Sink()
            return worker._sink

        with patch.object(_PlaybackWorker, '_ensure_sink', create_sink):
            engine = AudioEngine()
            thread = engine._thread
            try:
                finished = []
                engine.finished.connect(lambda: finished.append(True))
                samples = np.full((4800, 2), .5, dtype=np.float32)
                engine.begin_mix('synthetic', len(samples), DEFAULT_SR, 25)
                engine.install_mix(samples)
                engine.play()
                wait_for(lambda: finished)
                self.assertIs(captured[0][0], thread)
                self.assertEqual(len(captured[0][1]), (4800 - 1200) * 4)
                self.assertEqual(engine.position_ms(), 100)
                self.assertFalse(engine.playing)
            finally:
                engine.shutdown()
            self.assertFalse(thread.isRunning())


if __name__ == '__main__':
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    app = QApplication([])
    unittest.main()
