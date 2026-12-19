"""Stage the pinned, static Windows x64 tools beside the packaged application."""
from __future__ import annotations

import hashlib
from pathlib import Path
import shutil
import tempfile
import urllib.request
import zipfile

VERSION = "9.1"
BUILD = f"ffmpeg-{VERSION}-essentials_build"
URL = f"https://github.com/GyanD/codexffmpeg/releases/download/{VERSION}/{BUILD}.zip"
SHA256 = "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd"


def verified(path: Path) -> bool:
    digest = hashlib.sha256()
    with path.open("rb") as archive:
        for chunk in iter(lambda: archive.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest() == SHA256


def get_archive(cache: Path) -> Path:
    cache.mkdir(parents=True, exist_ok=True)
    archive = cache / f"{BUILD}.zip"
    if archive.is_file() and verified(archive):
        return archive
    print(f"Downloading {URL}", flush=True)
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        download = Path(tmp) / archive.name
        with urllib.request.urlopen(URL, timeout=90) as source, download.open("wb") as dest:
            shutil.copyfileobj(source, dest)
        if not verified(download):
            raise ValueError(f"FFmpeg SHA-256 mismatch for {URL}")
        download.replace(archive)
    return archive


def bundle_ffmpeg(cache: Path, app: Path) -> None:
    with zipfile.ZipFile(get_archive(cache)) as archive:
        for entry in ("bin/ffmpeg.exe", "bin/ffprobe.exe", "LICENSE", "README.txt"):
            target = app / "ffmpeg" / entry
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(f"{BUILD}/{entry}") as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)
