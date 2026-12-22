"""Write size limited JSONL segments and discover them in replay order"""

import json
import re
import threading

from pathlib import Path
from collections.abc import Iterator

from config import settings

DEFAULT_MAX_BYTES = settings.ingestion.log_max_bytes
MAX_SEGMENT_NUMBER = 99_999_999

def list_log_files(base_path: Path) -> list[Path]:
    pattern = re.compile(rf"{re.escape(base_path.stem)}\.(\d{{8}})"
                         rf"{re.escape(base_path.suffix)}")
    
    segments = []

    for candidate in base_path.parent.glob(f"{base_path.stem}.*{base_path.suffix}"):
        match = pattern.fullmatch(candidate.name)

        if match is None or not candidate.is_file():
            continue

        number = int(match.group(1))

        if number < 1:
            raise ValueError(f"Invalid segment number: {candidate}")
        
        segments.append((number, candidate))

    files = [path for _, path in sorted(segments)]

    if base_path.is_file():
        files.insert(0, base_path)

    return files

class RotatingJsonlWriter:
    def __init__(self, base_path: Path, max_bytes: int = DEFAULT_MAX_BYTES, *, allow_oversized: bool = False,) -> None:
        if max_bytes < 1:
            raise ValueError("Maximum file size must be positive.")
        
        self.base_path = base_path
        self.max_bytes = max_bytes
        self.allow_oversized = allow_oversized
        self.base_path.parent.mkdir(parents=True, exist_ok=True)

        segments = [path for path in list_log_files(base_path) if path != base_path]

        if segments:
            self._index = int(segments[-1].stem.rsplit(".", 1)[1])
        else:
            self._index = 1

        self._path = self._segment_path()
        self._new_file = not self._path.exists()
        self._size = 0 if self._new_file else self._path.stat().st_size

        if self._size:
            with self._path.open("rb") as source:
                source.seek(-1, 2)

                if source.read(1) != b"\n":
                    raise RuntimeError(f"Incomplete trailing record in {self._path}; " "repair it before appending.")
                
    def _segment_path(self) -> Path:
        if self._index > MAX_SEGMENT_NUMBER:
            raise RuntimeError("THe log has exhausted its segment numbers.")
        
        return self.base_path.with_name(f"{self.base_path.stem}.{self._index:08d}" f"{self.base_path.suffix}")
    
    def write(self, record: dict) -> None:
        if not isinstance(record, dict):
            raise TypeError("RotatingJsonlWriter.write() expects a dictionary.")

        payload = (json.dumps(record, allow_nan=False) + "\n").encode("utf-8")

        if len(payload) > self.max_bytes and not self.allow_oversized:
            raise ValueError(f"Record needs {len(payload)} bytes, " f"exceeding the {self.max_bytes}-byte limit.")
        
        if self._size and self._size + len(payload) > self.max_bytes:
            self._index += 1
            self._path = self._segment_path()
            self._size = 0
            self._new_file = True

        mode = "xb" if self._new_file else "ab"

        with self._path.open(mode) as output:
            output.write(payload)

        self._new_file = False
        self._size += len(payload)

def follow_log_lines(base_path: Path, stop: threading.Event, poll_interval: float = settings.ingestion.poll_seconds, *, start_offset: int = 0,) -> Iterator[tuple[Path, int, int, bytes]]:
    if poll_interval <= 0:
        raise ValueError("Polling interval must be positive.")
    
    while not stop.is_set():
        paths = list_log_files(base_path)

        if paths:
            current_path = paths[0]
            break

        stop.wait(poll_interval)
    else:
        return
    
    completed_bytes = 0
    for current_path in paths:
        size = current_path.stat().st_size
        if completed_bytes + size >= start_offset:
            break
        completed_bytes += size
    else:
        raise RuntimeError("Raw stream was truncated during resume")

    while not stop.is_set():
        with current_path.open("rb") as source:
            if start_offset:
                source.seek(start_offset - completed_bytes)
                start_offset = 0
            while not stop.is_set():
                position = source.tell()
                line = source.readline()

                if line.endswith(b"\n"):
                    stream_offset = completed_bytes + source.tell()
                    yield current_path, position, stream_offset, line
                    continue

                source.seek(position)
                paths = list_log_files(base_path)

                if current_path not in paths:
                    raise RuntimeError(f"Active log disappeared: {current_path}")
                
                index = paths.index(current_path)

                if index + 1 == len(paths):
                    stop.wait(poll_interval)
                    continue

                remaining = source.readline()
                source.seek(position)

                if remaining.endswith(b"\n"):
                    continue

                if remaining:
                    raise RuntimeError(f"Incomplete record in close segment " f"{current_path} as byte {position}.")
                
                completed_bytes += position
                current_path = paths[index + 1]
                break