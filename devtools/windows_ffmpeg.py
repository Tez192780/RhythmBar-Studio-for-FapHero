"""Stage the pinned, static Windows x64 tools beside the packaged application."""
from __future__ import annotations

from pathlib import Path
import shutil
import zipfile

from devtools.build_download import cached_download

VERSION = "9.1"
BUILD = f"ffmpeg-{VERSION}-essentials_build"
URL = f"https://github.com/GyanD/codexffmpeg/releases/download/{VERSION}/{BUILD}.zip"
SHA256 = "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd"


def bundle_ffmpeg(cache: Path, app: Path) -> None:
    with zipfile.ZipFile(cached_download(cache, URL, SHA256)) as archive:
        for entry in ("bin/ffmpeg.exe", "bin/ffprobe.exe", "LICENSE", "README.txt"):
            target = app / "ffmpeg" / entry
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(f"{BUILD}/{entry}") as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)
