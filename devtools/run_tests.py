"""Run isolated scripts by name, or select model, GUI, FFmpeg or reference checks."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
MODEL = {'test_editing.py', 'test_project_io.py', 'test_score.py', 'test_diagnostics.py', 'test_updater.py'}
MEDIA = {'test_architecture.py', 'test_export_e2e.py', 'test_storage_safety.py', 'test_workflows.py', 'smoke_test.py'}
REFERENCE = {'test_score.py', 'test_score_ui.py'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scripts', nargs='*')
    parser.add_argument('--group', choices=('all', 'model', 'gui', 'media', 'reference'), default='all')
    parser.add_argument('--reference-dir', type=Path, help='Path to a trusted BeatBarScore checkout')
    args = parser.parse_args()
    if args.scripts and args.group != 'all':
        parser.error('Select either --group or script names')
    discovered = {p.name for p in HERE.glob('test_*.py')} | {'smoke_test.py'}
    groups = {'all': discovered, 'model': MODEL, 'gui': discovered - MODEL - MEDIA,
              'media': MEDIA, 'reference': REFERENCE}
    scripts = args.scripts or sorted(groups[args.group])
    unknown = set(scripts) - discovered
    if unknown:
        parser.error(f'Unknown test scripts: {sorted(unknown)}')
    reference = args.reference_dir or Path(os.environ.get('RBAR_SCORE_REFERENCE', HERE.parent.parent / 'BeatBarScore'))
    reference = reference.resolve()
    if args.group == 'reference' and not (reference / 'beatbar_score').is_dir():
        print(f'SKIP reference: no BeatBarScore checkout at {reference}')
        return 0 if not args.reference_dir else 1
    if MEDIA.intersection(scripts):
        missing = [name for name in ('ffmpeg', 'ffprobe') if not shutil.which(name)]
        if missing:
            print('ERROR media tests require on PATH:', *missing)
            return 1
    failed = []
    optional = 0
    for name in scripts:
        with tempfile.TemporaryDirectory(prefix='rbar-test-') as root:
            env = dict(os.environ, QT_QPA_PLATFORM='offscreen', QT_LOGGING_RULES='qt.multimedia.*=false',
                       RBAR_CONFIG_DIR=root, APPDATA=root, HOME=root, USERPROFILE=root,
                       RBAR_SCORE_REFERENCE=str(reference), TEMP=root, TMP=root, TMPDIR=root,
                       PYTHONDONTWRITEBYTECODE='1')
            try:
                r = subprocess.run([sys.executable, '-X', 'utf8', str(HERE / name)], cwd=root, env=env,
                                   capture_output=True, encoding='utf-8', errors='replace', timeout=120)
            except subprocess.TimeoutExpired:
                failed.append(name)
                print('TIMEOUT', name, flush=True)
                continue
            skipped = [s for s in r.stdout.splitlines() if '跳过' in s]
            optional += len(skipped)
            if (r.returncode or 'Traceback (most recent call last)' in r.stderr
                    or (skipped and (args.group == 'reference' or args.reference_dir))):
                failed.append(name)
                print('FAIL', name, r.returncode, r.stdout[-2000:], r.stderr[-1500:], flush=True)
            else:
                print('OK', name, *skipped, flush=True)
    print(f'{len(scripts)-len(failed)}/{len(scripts)} scripts succeeded; optional skips: {optional}; failed: {failed}')
    return int(bool(failed))


if __name__ == '__main__':
    raise SystemExit(main())
