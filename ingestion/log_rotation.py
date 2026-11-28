"""Write size limited JSONL segments and discover them in replay order"""

import json
import re
from pathlib import Path

DEFAULT_MAX_BYTES = 16 * 1024 * 1024 # 16 MiB per file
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
    def __init__(self, base_path: Path, max_bytes: int = DEFAULT_MAX_BYTES) -> None:
        if max_bytes < 1:
            raise ValueError("Maximum file size must be positive.")
        
        self.base_path = base_path
        self.max_bytes = max_bytes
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
        payload = (json.dumps(record, allow_nan=False) + "\n").encode("utf-8")

        if len(payload) > self.max_bytes:
            raise ValueError(f"Record needs {len(payload)} bytes, " f"exceeding the {self.max_bytes}-byte limit.")
        
        if self._size + len(payload) > self.max_bytes:
            self._index += 1
            self._path = self._segment_path()
            self._size = 0
            self._new_file = True

        mode = "xb" if self._new_file else "ab"

        with self._path.open(mode) as output:
            output.write(payload)

        self._new_file = False
        self._size += len(payload)
