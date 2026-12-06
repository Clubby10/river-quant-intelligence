"""Resume an acknowledged raw stream only while its journal still covers it."""

import hashlib
import json
from pathlib import Path
from threading import Event

from .log_rotation import follow_log_lines, list_log_files

# A crash can resend the last batch. The RDB deduplicates those identities.
BATCH_SIZE = 1024
JOURNAL = "(last .tp.journals`logName;.tp.logCount;.tp.streamId)"
COVERED = """{[name;n;stream]
    names:.tp.journals`logName;
    counts:(-1_.tp.journals`logCount),.tp.logCount;
    (stream=.tp.streamId)&any (names=name)&counts>=n
    }"""


def _resume(connection, base: Path, cursor: Path):
    digest = hashlib.sha256()
    try:
        state = json.loads(cursor.read_bytes())
        offset = state["offset"]
        if type(offset) is not int or offset <= 0:
            return 0, digest
        remaining = offset
        for path in list_log_files(base):
            with path.open("rb") as source:
                while remaining and (chunk := source.read(min(remaining, 1024 * 1024))):
                    digest.update(chunk)
                    remaining -= len(chunk)
            if not remaining:
                break
        if remaining or digest.hexdigest() != state["sha256"]:
            return 0, hashlib.sha256()
        name, count, stream = state["journal"]
        if not isinstance(name, str) or type(count) is not int or count < 1 or type(stream) is not int:
            return 0, hashlib.sha256()
    except (FileNotFoundError, ValueError, KeyError, TypeError):
        return 0, hashlib.sha256()

    import pykx as kx

    if connection(COVERED, kx.SymbolAtom(name), count, stream).py() is not True:
        return 0, hashlib.sha256()
    return offset, digest


def pending_lines(connection, base: Path, stop: Event, interval: float, health):
    cursor = base.with_name(f".{base.name}.cursor")
    offset, digest = _resume(connection, base, cursor)
    if offset:
        health.record_writer_progress(offset, "blank")
        print(f"Resuming {base.name} at byte {offset:,}.", flush=True)
    pending = 0
    for entry in follow_log_lines(base, stop, interval, start_offset=offset):
        yield entry
        # The caller requests the next line only after acknowledgement or
        # recording a rejection. An exception leaves this line uncommitted.
        digest.update(entry[3])
        pending += 1
        if pending >= BATCH_SIZE:
            _save(connection, cursor, entry[2], digest)
            pending = 0

    if pending:
        _save(connection, cursor, entry[2], digest)


def _save(connection, cursor: Path, offset: int, digest) -> None:
    state = dict(offset=offset, sha256=digest.hexdigest(), journal=connection(JOURNAL).py())
    temporary = cursor.with_suffix(".tmp")
    temporary.write_text(json.dumps(state))
    temporary.replace(cursor)
