"""Run existing standalone tests in separate processes without user settings."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent


def main():
    scripts = ([HERE / name for name in sys.argv[1:]] or
               sorted(HERE.glob('test_*.py')) + [HERE / 'smoke_test.py'])
    failed = []
    for script in scripts:
        with tempfile.TemporaryDirectory(prefix='rbar-test-') as root:
            env = dict(os.environ, QT_QPA_PLATFORM='offscreen', QT_LOGGING_RULES='qt.multimedia.*=false',
                       RBAR_CONFIG_DIR=root, APPDATA=root, HOME=root, USERPROFILE=root,
                       TEMP=root, TMP=root, TMPDIR=root, PYTHONDONTWRITEBYTECODE='1')
            try:
                r = subprocess.run([sys.executable, '-X', 'utf8', str(script)], cwd=root, env=env,
                                   capture_output=True, encoding='utf-8', errors='replace', timeout=120)
            except subprocess.TimeoutExpired:
                failed.append(script.name)
                print('TIMEOUT', script.name, flush=True)
                continue
            if r.returncode or "Traceback (most recent call last)" in r.stderr:
                failed.append(script.name)
                print('FAIL', script.name, r.returncode, r.stdout[-2000:], r.stderr[-1500:])
            else:
                print('OK', script.name, *[s for s in r.stdout.splitlines() if '跳过' in s], flush=True)
    print(f'{len(scripts)-len(failed)}/{len(scripts)} scripts succeeded; failed: {failed}')
    return int(bool(failed))


if __name__ == '__main__':
    raise SystemExit(main())
