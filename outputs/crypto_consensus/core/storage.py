"""Crash-safe snapshots, single-writer locks and bounded JSON Lines journals."""
from __future__ import annotations

import errno
import json
import hashlib
import os
import tempfile
import time
from contextlib import contextmanager, suppress
from datetime import datetime, timezone
from pathlib import Path


class Busy(RuntimeError):
    pass


@contextmanager
def exclusive(path: Path):
    """The OS releases this lock automatically on death, even with a stale lockfile."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        if not path.stat().st_size:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise Busy(path.name) from exc
        else:
            import fcntl
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise Busy(path.name) from exc
        try:
            yield
        finally:
            if os.name == "nt":
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle, fcntl.LOCK_UN)


def locked(path: Path) -> bool:
    try:
        with exclusive(path):
            return False
    except Busy:
        return True


_PULSES = frozenset({"supervisor.json", "guardian.json", "status.json"})
# Access or share conflict, temporary memory / system resource exhaustion.
# No retries for missing data, bad paths, full disks or invalid JSON.
_BRIEF_WINDOWS_ERRORS = frozenset({5, 8, 14, 32, 33, 1450, 1455})


def _brief_pulse_error(path: Path, error: OSError) -> bool:
    return path.name in _PULSES and getattr(error, "winerror", None) in _BRIEF_WINDOWS_ERRORS


def _brief_pulse_read_error(path: Path, error: OSError) -> bool:
    if _brief_pulse_error(path, error):
        return True
    # Windows Path.read_text can report a rename/share conflict as errno 13
    # without setting winerror. Only reopen these three disposable snapshots,
    # within the existing 85 ms sleep budget. Do not change any write retry.
    return (os.name == "nt" and path.name in _PULSES and isinstance(error, PermissionError)
            and error.errno == errno.EACCES and getattr(error, "winerror", None) is None)


def _read_text(path: Path) -> str:
    # Windows can briefly deny a reader while the heartbeat file is replaced.
    # Open a new handle each time. Never retry a missing, stale or malformed
    # heartbeat, reopen other files, or return a previous reading.
    for delay in (.010, .025, .050):
        try:
            return path.read_text(encoding="utf-8")
        except OSError as exc:
            if not _brief_pulse_read_error(path, exc):
                raise
            time.sleep(delay)
    return path.read_text(encoding="utf-8")


def read(path: Path) -> dict:
    try:
        value = json.loads(_read_text(path))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def encode(value: dict) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def fingerprint(value: dict) -> str:
    payload = json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def write(path: Path, value: dict):
    write_text(path, encode(value))


def replace_file(temp: Path, path: Path):
    # Windows readers can briefly hold a share mode that forbids replacement.
    for delay in (.01, .025, .05, .10):
        try:
            os.replace(temp, path)
            return
        except PermissionError:
            time.sleep(delay)
    os.replace(temp, path)


def write_text(path: Path, data: str):
    if path.name not in _PULSES:
        return _write_once(path, data)
    # Retry only these replaceable snapshots. Keep their original timestamps,
    # never append a record twice, and never suppress a failed final attempt.
    deadline = time.monotonic() + .40
    for delay in (.010, .025, .050, .100, .150, None):
        try:
            return _write_once(path, data)
        except OSError as exc:
            if (delay is None or not _brief_pulse_error(path, exc)
                    or time.monotonic() + delay > deadline):
                exc.pip_pulse = path.name
                raise
            time.sleep(delay)


def _write_once(path: Path, data: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=path.parent, encoding="utf-8",
                                         prefix=path.name + ".", delete=False) as f:
            temp = Path(f.name)
            f.write(data)
            f.flush()
        if path.name in _PULSES and os.name == "nt":
            # The caller owns the one retry budget across open/write/close/rename.
            try:
                os.replace(temp, path)
            except OSError as exc:
                if path.name == "status.json":
                    exc.pip_atomic_replace = True
                raise
        else:
            replace_file(temp, path)
        if path.name in _PULSES:
            temp = None  # A successful rename consumed the temporary file.
    finally:
        if temp is not None:
            if path.name in _PULSES:
                # Preserve the original error, including its numeric OS code.
                with suppress(OSError):
                    temp.unlink(missing_ok=True)
            else:
                temp.unlink(missing_ok=True)


def append(path: Path, event: dict):
    """Keep at most four 8 MiB segments per journal. One writer per journal."""
    path.parent.mkdir(parents=True, exist_ok=True)
    at = datetime.fromtimestamp(event["at"], tz=timezone.utc).isoformat(timespec="seconds")
    line = encode({"utc": at, **event}) + "\n"
    if path.exists() and path.stat().st_size + len(line) > 8 * 1024 * 1024:
        for i in (3, 2, 1):
            src = path.with_suffix(f".{i-1}.jsonl") if i > 1 else path
            if src.exists():
                replace_file(src, path.with_suffix(f".{i}.jsonl"))
    with path.open("a", encoding="utf-8") as f:
        f.write(line)
