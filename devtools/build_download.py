"""Cache verified Windows build inputs and replace incomplete downloads atomically."""
import hashlib
from pathlib import Path
import shutil
import tempfile
import urllib.request


def verified(path: Path, sha256: str) -> bool:
    digest = hashlib.sha256()
    with path.open("rb") as archive:
        for chunk in iter(lambda: archive.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest() == sha256


def cached_download(cache: Path, url: str, sha256: str) -> Path:
    cache.mkdir(parents=True, exist_ok=True)
    archive = cache / url.rsplit("/", 1)[1]
    if archive.is_file() and verified(archive, sha256):
        return archive
    print(f"Downloading {url}", flush=True)
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        download = Path(tmp) / archive.name
        with urllib.request.urlopen(url, timeout=90) as source, download.open("wb") as dest:
            shutil.copyfileobj(source, dest)
        if not verified(download, sha256):
            raise ValueError(f"SHA-256 mismatch for {url}")
        download.replace(archive)
    return archive
