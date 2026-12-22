"""Fingerprint immutable local files without loading historical rows into q."""

import hashlib
from pathlib import Path

from config import settings


def stamp(path: Path) -> str:
    info = path.stat()
    identity = (str(path), info.st_dev, info.st_ino, info.st_size,
                info.st_mtime_ns, info.st_ctime_ns)
    return hashlib.sha256(repr(identity).encode()).hexdigest()


def files(root: Path):
    for path in sorted(root.iterdir()):
        if path.is_dir():
            yield from files(path)
        else:
            yield path


if __name__ == "__main__":
    data = settings.paths.data_dir
    indexes_dir = data / "recovery" / "ids"
    indexes_dir.mkdir(parents=True, exist_ok=True)
    indexes = "".join(stamp(path) for path in files(indexes_dir))
    print(hashlib.sha256(indexes.encode()).hexdigest())
    for root in ("hdb", "late", "quote_hdb", "quote_late"):
        for path in files(data / root):
            print(stamp(path))
    print("end")
