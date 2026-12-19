"""Build both Windows x64 installers and both portable archives from one clean freeze."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
import zipfile

from devtools.build_download import cached_download
from devtools.check_package import verify
from rbar import APP_NAME, __version__

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / 'build'
OUTPUT = ROOT / 'dist' / 'release'
PREFIX = f'{APP_NAME}-v{__version__}-Win64'
INNO = '6.7.4'
TAG = 'is-' + INNO.replace('.', '_')


def compiler() -> Path:
    # The pinned compiler is portable. ISCC allows a local installation instead.
    if os.environ.get('ISCC'):
        iscc = Path(os.environ['ISCC']).resolve(strict=True)
    else:
        dest = BUILD / f'inno-{INNO}'
        iscc = dest / 'ISCC.exe'
        if not iscc.is_file():
            setup = cached_download(
                BUILD, f'https://github.com/jrsoftware/issrc/releases/download/{TAG}/innosetup-{INNO}.exe',
                'a549929319f9120716677c685535ca4671e4b937b5fdc87e2585f32d8eb30e8c')
            subprocess.run([setup, '/PORTABLE=1', '/CURRENTUSER', '/VERYSILENT', '/SUPPRESSMSGBOXES',
                            '/NORESTART', '/NOICONS', f'/DIR={dest}'], check=True, timeout=120)
    if not (iscc.parent / 'Languages' / 'English.isl').is_file():
        cached_download(
            BUILD, f'https://raw.githubusercontent.com/jrsoftware/issrc/{TAG}/Files/Languages/Unofficial/ChineseSimplified.isl',
            '7d544b9bb1d142cfa11f2e5d3cc8abe2e55f8e066c5124e3772675aa236e1278')
    return iscc


def portable(app: Path, output: Path, edition: str) -> Path:
    package = output / f'{PREFIX}-Portable-{edition}.zip'
    with zipfile.ZipFile(package, 'x', compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(ROOT / 'LICENSE', f'{APP_NAME}/LICENSE')
        for file in sorted(app.rglob('*')):
            if edition == 'Lite' and file.relative_to(app).parts[0] == 'ffmpeg':
                continue
            if file.is_file():
                archive.write(file, file.relative_to(app.parent))
    # Exercise the actual archive in another location, including its ZIP CRCs.
    with tempfile.TemporaryDirectory(dir=app.parent) as tmp:
        with zipfile.ZipFile(package) as archive:
            archive.extractall(tmp)
        tools = app / 'ffmpeg' / 'bin' if edition == 'Lite' else None
        verify(Path(tmp) / APP_NAME / f'{APP_NAME}.exe', external_tools=tools)
    return package


def checksum(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as file:
        for block in iter(lambda: file.read(1024 * 1024), b''):
            digest.update(block)
    return f'{digest.hexdigest()}  {path.name}\n'


def main() -> None:
    if sys.platform != 'win32' or platform.machine().lower() not in ('amd64', 'x86_64') or sys.maxsize < 2**32:
        raise SystemExit('Use Windows x64 and 64-bit Python.')
    if not re.fullmatch(r'\d+\.\d+\.\d+', __version__):
        raise SystemExit('Use a numeric major.minor.patch release version in rbar/__init__.py.')
    BUILD.mkdir(exist_ok=True)
    iscc = compiler()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='win64-', dir=BUILD) as tmp:
        work = Path(tmp)
        app = work / 'dist' / APP_NAME
        subprocess.run([sys.executable, '-B', '-X', 'utf8', '-m', 'PyInstaller', '--noconfirm',
                        '--workpath', work / 'freeze', '--distpath', app.parent, 'package.spec'],
                       cwd=ROOT, check=True)
        # Tests can use the pinned tools even when the build machine has no FFmpeg installation.
        env = dict(os.environ, PATH=str(app / 'ffmpeg' / 'bin') + os.pathsep + os.environ['PATH'])
        subprocess.run([sys.executable, '-B', '-X', 'utf8', 'devtools/run_tests.py'],
                       cwd=ROOT, env=env, check=True)
        release = work / 'release'
        release.mkdir()
        packages = []
        for edition in ('Lite', 'Full'):
            print(f'Building {edition}', flush=True)
            packages.append(portable(app, release, edition))
            subprocess.run([iscc, '/Q', f'/DAppDir={app}', f'/DEdition={edition}',
                            f'/DAppVersion={__version__}', f'/O{release}', ROOT / 'installer' / 'BeatBar-Studio.iss'],
                           cwd=ROOT, check=True)
            packages.append(release / f'{PREFIX}-Setup-{edition}.exe')
        hashes = ''.join(checksum(path) for path in packages)
        (release / 'SHA256SUMS.txt').write_text(hashes, encoding='ascii', newline='\n')
        # One directory rename publishes a complete set. Preserve earlier builds of the same version.
        target = OUTPUT / f'v{__version__}'
        if target.exists():
            target = OUTPUT / f'v{__version__}-{work.name}'
        release.rename(target)
        print(hashes, f'Output: {target}', sep='\n')


if __name__ == '__main__':
    main()
