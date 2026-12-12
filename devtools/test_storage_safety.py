"""真实 FFmpeg、目录发布和工程文件保护回归。仅在临时目录中运行。"""
import subprocess
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication
from rbar.demo import make_demo_project
from rbar.audio import find_ffprobe, find_ffmpeg
from rbar.exporter import export_video, check_output_writable
from rbar.model import Project
from rbar.services.projects import ProjectStore


class StorageTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.p = make_demo_project(bars=4)
        ex = self.p.export
        ex.width, ex.height, ex.supersample = 320, 48, 1
        ex.fmt, ex.fps = 'mov_qtrle', 10
        ex.range_mode, ex.t_start, ex.t_end = 'custom', 0, 400

    def test_keep_previous(self):
        path = self.folder / '成品.mov'
        path.write_bytes(b'original')
        for limit in (0, 2):
            calls = iter(range(10))
            out = export_video(self.p, str(path), is_cancelled=lambda: next(calls) >= limit)
            self.assertTrue(out.cancelled)
            self.assertEqual(path.read_bytes(), b'original')
        with patch('rbar.exporter._quality_preset', return_value=['-c:v', 'nonexistent_encoder']):
            with self.assertRaises(RuntimeError):
                export_video(self.p, str(path))
        with patch('rbar.exporter.os.replace', side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                export_video(self.p, str(path))
        self.assertEqual(list(self.folder.iterdir()), [path])
        self.assertEqual(path.read_bytes(), b'original')

    def test_video_formats(self):
        ffmpeg = find_ffmpeg()
        ffprobe = find_ffprobe(ffmpeg)
        for fmt, ext in [('mov_qtrle', 'mov'), ('mov_prores', 'mov'), ('webm_vp8', 'webm'),
                         ('webm_vp9', 'webm'), ('mp4_black', 'mp4')]:
            with self.subTest(fmt=fmt):
                self.p.export.fmt = fmt
                path = str(self.folder / f'{fmt}.{ext}')
                result = export_video(self.p, path, ffmpeg=ffmpeg)
                self.assertEqual(result.frames, 4)
                raw = subprocess.check_output([ffprobe, '-v', 'error', '-count_frames', '-show_streams',
                                               '-show_format', '-of', 'json', path])
                data = json.loads(raw)
                stream = data['streams'][0]
                self.assertEqual(int(stream['nb_read_frames']), 4)
                self.assertAlmostEqual(float(data['format']['duration']), .4, places=2)
                if fmt.startswith('webm'):
                    self.assertEqual(stream['tags'].get('alpha_mode'), '1')
                elif fmt.startswith('mov'):
                    self.assertIn('a', stream['pix_fmt'])
                else:
                    self.assertEqual(stream['pix_fmt'], 'yuv420p')

    def test_png(self):
        self.p.export.fmt = 'png_seq'
        folder = self.folder / 'test.version.2'
        folder.mkdir()
        (folder / 'keep.png').write_bytes(b'keep')
        self.assertFalse(check_output_writable(str(folder), sequence=True))
        res = export_video(self.p, str(folder))
        first = Path(res.path).parent
        self.assertTrue(first.is_relative_to(folder))
        self.assertEqual(len(list(first.glob('*.png'))), 4)
        self.p.export.t_end = 200
        second = Path(export_video(self.p, str(folder)).path).parent
        self.assertNotEqual(first, second)
        self.assertEqual(len(list(second.glob('*.png'))), 2)
        export_video(self.p, str(folder), is_cancelled=lambda: True)
        self.assertEqual(len(list(folder.iterdir())), 3)
        self.assertEqual((folder / 'keep.png').read_bytes(), b'keep')

    def test_cleanup(self):
        path = str(self.folder / 'A.rbarproj')
        backup = Path(path + '.autosave.backup.rbarproj')
        backup.write_bytes(b'mine')
        ProjectStore.cleanup_autosaves(path)
        self.assertEqual(backup.read_bytes(), b'mine')

    def test_invalid(self):
        for data in ({'app': 'foreign'}, {'version': 999, 'chart': {}}, {'chart': []}, {}):
            with self.assertRaises(ValueError):
                Project().load_dict(data)


if __name__ == '__main__':
    app = QApplication([])
    unittest.main()
