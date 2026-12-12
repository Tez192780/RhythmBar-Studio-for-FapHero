"""Failure paths must report errors without destroying previously saved files."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rbar import segments, stylepack
from rbar.model import Project
from rbar.settings import AppSettings
from rbar.storage import atomic_text


class DiagnosticsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        env = patch.dict(os.environ, RBAR_CONFIG_DIR=folder.name)
        env.start()
        self.addCleanup(env.stop)

    def test_config_failure(self):
        settings = AppSettings()
        path = Path(settings.config_path)
        original = path.read_bytes()
        with patch('rbar.storage.os.replace', side_effect=PermissionError('locked')), self.assertLogs(level='WARNING'):
            self.assertFalse(settings.save())
        self.assertIn('locked', settings.take_error())
        self.assertIsNone(settings.take_error())
        self.assertEqual(path.read_bytes(), original)
        self.assertFalse(list(self.root.glob('.rbar-*')))

    def test_atomic_auxiliary_files(self):
        p = Project()
        dest = self.root / 'segments.json'
        dest.write_bytes(b'original')
        with self.assertRaises(ValueError), atomic_text(str(dest)) as out:
            out.write('partial')
            raise ValueError('interrupted')
        with patch('rbar.storage.os.replace', side_effect=PermissionError('locked')):
            with self.assertRaises(PermissionError):
                segments.save(p.theme, str(dest))
            with self.assertRaises(PermissionError):
                stylepack.save_pack(p.theme, p.render, str(self.root / 'pack'))
        self.assertEqual(list(self.root.iterdir()), [dest])
        self.assertEqual(dest.read_bytes(), b'original')

    def test_failed_segment_load_is_transactional(self):
        p = Project()
        dest = self.root / 'segments.json'
        dest.write_text('{"segments": [{"start_ms": 120}], "fade": {}}', 'utf8')
        before = p.theme.to_dict()
        with patch('rbar.segments.FadeSettings.from_dict', side_effect=ValueError('invalid fade')):
            with self.assertRaises(ValueError):
                segments.load(p.theme, str(dest))
        self.assertEqual(p.theme.to_dict(), before)


if __name__ == '__main__':
    unittest.main()
