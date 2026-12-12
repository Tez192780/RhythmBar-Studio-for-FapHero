"""Compare a trusted baseline checkout against this checkout in isolated processes.

Usage: python devtools/compare_refactor.py PATH_TO_BASELINE
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def capture(root: Path, project_file: Path) -> None:
    sys.path.insert(0, str(root))
    import numpy as np
    from PySide6.QtWidgets import QApplication
    from rbar.audio import estimate_bpm, estimate_offset, onset_envelope, resample_pcm
    from rbar.demo import make_demo_project
    from rbar.exporter import render_frame_image
    from rbar.model import EffectCue, EffectSpec, Project, StatSegment

    app = QApplication([])
    project = make_demo_project(bars=16)
    project.render.progress_bar = project.render.beat_counter = True
    project.render.stat_segments = [StatSegment(0, 1250), StatSegment(1250, 0)]
    kinds = ('glow', 'burst', 'shake', 'stripe', 'flash')
    project.effects = [EffectCue(1000, [EffectSpec(k, 350, 1.0) for k in kinds])]
    project.save(str(project_file))
    project = Project.load(str(project_file))
    result = {}
    for flow in ('rtl', 'ltr', 'converge'):
        for judge in ('diamond', 'dumbbell'):
            project.render.flow = flow
            project.theme.judge.mode = judge
            for ms in (0, 100, 999, 1000, 1150, 1249, 1250, 1349, 1350, 2500, 5000, 12000):
                frame = render_frame_image(project, ms, 1280, 120, 2)
                result[f'{flow}/{judge}/{ms}'] = hashlib.sha256(frame.constBits()).hexdigest()
    samples = np.zeros((480000, 2), np.float32)
    samples[::24000] = 1
    for rate in (.5, .85, 1, 1.5):
        result[f'pcm/{rate}'] = hashlib.sha256(resample_pcm(samples, rate)).hexdigest()
    result['onsets'] = hashlib.sha256(onset_envelope(samples)).hexdigest()
    result['bpm'] = estimate_bpm(samples)
    result['offset'] = estimate_offset(samples, 120.0)
    print(json.dumps(result))
    app.quit()


def compare(baseline: Path, temp: Path) -> None:
    roots = [baseline, ROOT]
    projects = [temp / f'sample{i}.rbarproj' for i in range(2)]
    results = []
    for index, root in enumerate(roots):
        if not (root / 'main.py').is_file() or not (root / 'rbar' / '__init__.py').is_file():
            raise SystemExit(f'Not a RhythmBar Studio checkout: {root}')
        env = dict(os.environ, QT_QPA_PLATFORM='offscreen', QT_LOGGING_RULES='qt.multimedia.*=false',
                   RBAR_SELFTEST_MS='900', RBAR_CONFIG_DIR=str(temp / f'config{index}'),
                   HOME=str(temp), USERPROFILE=str(temp), APPDATA=str(temp))
        command = [sys.executable, '-B', '-X', 'utf8', str(Path(__file__).resolve()),
                   str(root), '--capture', str(projects[index])]
        results.append(json.loads(subprocess.check_output(command, cwd=temp, env=env, timeout=60)))
    differences = [key for key in results[0].keys() | results[1].keys()
                   if results[0].get(key) != results[1].get(key)]
    if differences:
        raise SystemExit(f'Changed outputs: {sorted(differences)}')
    if projects[0].read_bytes() != projects[1].read_bytes():
        raise SystemExit('Serialized projects differ')
    for index, root in enumerate(roots):
        env['RBAR_CONFIG_DIR'] = str(temp / f'config{index}')
        command = [sys.executable, '-B', '-X', 'utf8', str(root / 'main.py'), str(projects[1-index])]
        run = subprocess.run(command, cwd=temp, env=env, timeout=20, capture_output=True)
        if run.returncode or b'Traceback' in run.stderr:
            raise SystemExit(f'Launch failed: {root}: {run.stderr[-1000:]!r}')
    print('Matched: 72 frames, 7 audio outputs, project bytes. Both application launches succeeded.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('--capture', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.capture:
        capture(args.baseline.resolve(), args.capture)
    else:
        with tempfile.TemporaryDirectory(prefix='rbar-compare-') as folder:
            compare(args.baseline.resolve(), Path(folder))
