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
from rbar import APP_NAME
from rbar.demo import make_demo_project


def launch(binary: Path, folder: Path, project: Path | None = None, *, external_tools: Path | None = None):
    env = dict(os.environ, QT_QPA_PLATFORM='offscreen', RBAR_CONFIG_DIR=str(folder),
               RBAR_SELFTEST_MS='700', RBAR_SELFTEST_EXPORT='1' if project else '0',
               TEMP=str(folder), TMP=str(folder), TMPDIR=str(folder),
               HOME=str(folder), USERPROFILE=str(folder), APPDATA=str(folder))
    if sys.platform == 'win32':
        env['PATH'] = os.path.join(os.environ['SystemRoot'], 'System32')
        if external_tools:
            env['PATH'] = str(external_tools) + os.pathsep + env['PATH']
    args = [str(binary)]
    if project:
        args.append(str(project))
    result = subprocess.run(args, cwd=folder, env=env, capture_output=True, timeout=90)
    log = folder / 'beatbar-studio.log'
    report = result.stderr.decode('utf8', 'replace')
    if log.exists():
        report += log.read_text('utf8', errors='replace')
    if result.returncode != 0 or 'Traceback (most recent call last)' in report:
        raise RuntimeError(f'Packaged launch returned {result.returncode}: {report[-2500:]}')
    if not (folder / 'rbar_settings.json').exists():
        raise RuntimeError('Missing settings: application did not initialize')


def verify(binary: Path, *, external_tools: Path | None = None):
    if binary.suffix == '.app':
        binary = binary / 'Contents' / 'MacOS' / APP_NAME
    if not binary.is_file():
        raise FileNotFoundError(binary)
    if sys.platform == 'win32':
        bundled = binary.parent / 'ffmpeg'
        if external_tools and bundled.exists():
            raise RuntimeError('Lite package includes FFmpeg')
        tools = external_tools or bundled / 'bin'
        probe = tools / 'ffprobe.exe'
        for tool in (tools / 'ffmpeg.exe', probe):
            subprocess.run([tool, '-version'], stdout=subprocess.DEVNULL, check=True, timeout=15)
    else:
        probe = shutil.which('ffprobe')
        if not probe or not shutil.which('ffmpeg'):
            raise RuntimeError('Both ffmpeg and ffprobe must be on PATH for the packaged check')
    with tempfile.TemporaryDirectory(prefix='rbar-package-') as tmp:
        folder = Path(tmp)
        launch(binary, folder, external_tools=external_tools)
        if sys.platform == 'win32':
            settings = json.loads((folder / 'rbar_settings.json').read_text('utf8'))
            expected = str(tools / 'ffmpeg.exe') if external_tools else ''
            if os.path.normcase(settings['ffmpeg']) != os.path.normcase(expected):
                raise RuntimeError(f"Unexpected FFmpeg path: {settings['ffmpeg']}")
        print('PASS cold start and exit', flush=True)
        path = folder / '含空格 sample.rbarproj'
        project = make_demo_project(bars=4)
        ex = project.export
        ex.width, ex.height, ex.fps, ex.supersample = 320, 48, 10, 1
        ex.fmt, ex.range_mode, ex.t_start, ex.t_end = 'mov_qtrle', 'custom', 0, 400
        project.save(str(path))
        launch(binary, folder, path, external_tools=external_tools)
        raw = subprocess.check_output([probe, '-v', 'error', '-count_frames', '-select_streams', 'v:0',
                                       '-show_streams', '-of', 'json', str(folder / 'probe.mov')], timeout=20)
        stream = json.loads(raw)['streams'][0]
        properties = stream['codec_name'], stream['width'], stream['height'], int(stream['nb_read_frames'])
        if properties != ('qtrle', 320, 48, 4) or 'a' not in stream['pix_fmt']:
            raise RuntimeError(f'Unexpected stream: {properties}, {stream["pix_fmt"]}')
        print('PASS open project, export, exit and ffprobe:', properties, stream['pix_fmt'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    default = (f'{APP_NAME}.app' if sys.platform == 'darwin' else f'{APP_NAME}/{APP_NAME}.exe')
    parser.add_argument('binary', nargs='?', type=Path, default=ROOT / 'dist' / default)
    parser.add_argument('--external-tools', type=Path, help='Directory containing ffmpeg and ffprobe for Lite')
    args = parser.parse_args()
    verify(args.binary.resolve(), external_tools=args.external_tools.resolve() if args.external_tools else None)
