"""Launch the packaged application twice, then verify the rendered movie externally."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from rbar.demo import make_demo_project


def launch(binary: Path, folder: Path, project: Path | None = None):
    env = dict(os.environ, QT_QPA_PLATFORM='offscreen', RBAR_CONFIG_DIR=str(folder),
               RBAR_SELFTEST_MS='700', RBAR_SELFTEST_EXPORT='1' if project else '0',
               TEMP=str(folder), TMP=str(folder), TMPDIR=str(folder),
               HOME=str(folder), USERPROFILE=str(folder), APPDATA=str(folder))
    args = [str(binary)]
    if project:
        args.append(str(project))
    result = subprocess.run(args, cwd=folder, env=env, capture_output=True, timeout=90)
    log = folder / 'rhythmbar.log'
    report = result.stderr.decode('utf8', 'replace')
    if log.exists():
        report += log.read_text('utf8', errors='replace')
    if result.returncode != 0 or 'Traceback (most recent call last)' in report:
        raise RuntimeError(f'Packaged launch returned {result.returncode}: {report[-2500:]}')
    if not (folder / 'rbar_settings.json').exists():
        raise RuntimeError('Missing settings: application did not initialize')


def verify(binary: Path):
    if binary.suffix == '.app':
        binary = binary / 'Contents' / 'MacOS' / 'RhythmBarStudio'
    if not binary.is_file():
        raise FileNotFoundError(binary)
    probe = shutil.which('ffprobe')
    if not probe or not shutil.which('ffmpeg'):
        raise RuntimeError('Both ffmpeg and ffprobe must be on PATH for the packaged check')
    with tempfile.TemporaryDirectory(prefix='rbar-package-') as tmp:
        folder = Path(tmp)
        launch(binary, folder)
        print('PASS cold start and exit', flush=True)
        path = folder / '含空格 sample.rbarproj'
        project = make_demo_project(bars=4)
        ex = project.export
        ex.width, ex.height, ex.fps, ex.supersample = 320, 48, 10, 1
        ex.fmt, ex.range_mode, ex.t_start, ex.t_end = 'mov_qtrle', 'custom', 0, 400
        project.save(str(path))
        launch(binary, folder, path)
        raw = subprocess.check_output([probe, '-v', 'error', '-count_frames', '-select_streams', 'v:0',
                                       '-show_streams', '-of', 'json', str(folder / 'probe.mov')], timeout=20)
        stream = json.loads(raw)['streams'][0]
        properties = stream['codec_name'], stream['width'], stream['height'], int(stream['nb_read_frames'])
        if properties != ('qtrle', 320, 48, 4) or 'a' not in stream['pix_fmt']:
            raise RuntimeError(f'Unexpected stream: {properties}, {stream["pix_fmt"]}')
        print('PASS open project, export, exit and ffprobe:', properties, stream['pix_fmt'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    default = ('RhythmBarStudio.app' if sys.platform == 'darwin' else '节奏条工作室/节奏条工作室.exe')
    parser.add_argument('binary', nargs='?', type=Path, default=ROOT / 'dist' / default)
    verify(parser.parse_args().binary.resolve())
