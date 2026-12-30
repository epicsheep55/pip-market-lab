"""Independent expectations for interrupted synthetic file moves.

The table is separate from the candidate implementation. A matching digest
alone cannot establish original ownership. Each case uses a fresh folder.
"""

import hashlib
import json
import os
from pathlib import Path
import tempfile

HERE = Path(__file__).resolve().parent
SOURCE, PENDING = "source.dat", "source.pending"
DATA = b"recorded original"
CHANGED = DATA[:-1] + b"!"
STAMP = 1700000000000000000
TABLE = {
    "initial": "ready",
    "interrupted": "pending",
    "prior_swap_different": "hold",
    "prior_swap_identical": "hold",
    "pending_occupied_different": "hold",
    "pending_occupied_identical": "hold",
    "pending_swap_different": "hold",
    "pending_swap_identical": "hold",
    "pending_digest_only": "hold",
    "target_occupied_different": "hold",
    "target_occupied_identical": "hold",
    "unrecorded_destination": "hold",
    "both_missing": "hold",
    "ticket_target_changed": "hold",
}


def require(test, reason):
    if not test:
        raise ValueError(reason)


def evidence(path):
    stat = path.stat()
    identity = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_nlink)
    return identity, hashlib.sha256(path.read_bytes()).digest()


def snapshot(folder):
    return {entry.name: evidence(entry) for entry in folder.iterdir()}


def create(path, data):
    with path.open("xb") as stream:
        stream.write(data)
    os.utime(path, ns=(STAMP, STAMP))


def prepare(folder, case, capture=None):
    require(folder.resolve().parent == HERE and not any(folder.iterdir()), "fresh synthetic folder")
    target, pending, spare = folder / SOURCE, folder / PENDING, folder / "elsewhere.dat"
    create(target, DATA)
    original = evidence(target)
    require(original[0][1] and original[0][-1] == 1, "unique file required")
    recorded_target = SOURCE
    if capture is not None:
        capture(folder)
        require(evidence(target) == original and not pending.exists(), "capture changed the input")
    if case == "initial":
        pass
    elif case.startswith("prior_swap_"):
        os.rename(target, spare)
        create(target, DATA if case.endswith("_identical") else CHANGED)
    elif case.startswith("pending_occupied_"):
        create(pending, DATA if case.endswith("_identical") else CHANGED)
    elif case == "unrecorded_destination":
        os.rename(target, spare)
    elif case == "both_missing":
        target.unlink()
    else:
        os.rename(target, pending)
        if case.startswith("pending_swap_"):
            os.rename(pending, spare)
            create(pending, DATA if case.endswith("_identical") else CHANGED)
        elif case == "pending_digest_only":
            with pending.open("r+b") as stream:
                stream.write(CHANGED)
            os.utime(pending, ns=(STAMP, STAMP))
            now = evidence(pending)
            require(now[0] == original[0] and now[1] != original[1], "digest-only witness")
        elif case.startswith("target_occupied_"):
            create(target, DATA if case.endswith("_identical") else CHANGED)
        elif case == "ticket_target_changed":
            recorded_target = spare.name
        else:
            require(case == "interrupted", "unrecognized case")
    if case.endswith(("_identical", "_different")):
        outsider = pending if case.startswith("pending_") else target
        other = evidence(outsider)
        require(other[0][:2] != original[0][:2] and other[0][2:] == original[0][2:],
                "independent object with matching length and time")
        require((other[1] == original[1]) == case.endswith("_identical"), "content control")
    return recorded_target, original


def expected(record, files):
    path, original = record
    if path != SOURCE:
        return "hold"
    if files.get(SOURCE) == original and PENDING not in files:
        return "ready"
    if files.get(PENDING) == original and SOURCE not in files:
        return "pending"
    return "hold"


def verify():
    rows = {}
    for case, state in TABLE.items():
        with tempfile.TemporaryDirectory(prefix="table-", dir=HERE) as name:
            folder = Path(name)
            record = prepare(folder, case)
            before = snapshot(folder)
            rows[case] = expected(record, before)
            require(rows[case] == state and snapshot(folder) == before, case)
    return dict(expected=rows, ready=1, pending=1, hold=sum(v == "hold" for v in rows.values()),
                candidate_invoked=False)


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
