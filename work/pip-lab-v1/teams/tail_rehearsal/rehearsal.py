"""One local rehearsal. All files are invented here under a fresh private test directory."""
from dataclasses import dataclass
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from controls import HERE, check, sha
from gate import gate
from model import bundle, encoded


@dataclass(frozen=True)
class Reading:
    status: str
    pending: bool
    digest: str | None
    count: int


def exercise(expected, snapshot, initial, *, interrupt="", cut=None):
    """One independently anchored pending marker and two further local inspections.

    There is no caller-supplied file name or user data source. The only candidate write
    is to a temporary copy. The incoming record and witness files are read-only thereafter.
    """
    check(interrupt in {"", "before", "changed_before", "changed_after", "before_sync",
                        "after_sync", "before_clear", "after_clear", "changed_after_read"})
    check(type(expected) is int and 1 <= expected <= 4)
    check(initial is None or type(initial) is bytes)
    check(snapshot is None or type(snapshot) is bytes)
    check(cut is None or (type(cut) is int and cut >= 0 and not interrupt))
    with TemporaryDirectory(dir=HERE, prefix="paper-") as folder:
        root = Path(folder)
        check(root.resolve() == root and root.parent == HERE)
        before, witness, work = (root/n for n in ("initial.dat", "witness.dat", "trial.dat"))
        # Exclusive creation, no replacement of prior evidence.
        for path, data in ((before, initial), (witness, snapshot), (work, initial)):
            if data is not None:
                with path.open("xb") as f:
                    check(f.write(data) == len(data))

        def get(path):
            return path.read_bytes() if path.is_file() else None

        def proof(conflict):
            # Simulate a new contradictory report without altering the frozen input.
            data = get(witness)
            return b"conflict" if conflict else data

        pending = True
        readings = []
        disputed = False
        # The initial pending identity is independent of the current witness, even on restart.
        expected_bytes = encoded(bundle(expected))

        def step(stop, limit):
            nonlocal pending
            raw = get(work)
            evidence = proof(False)
            if not pending:
                check(gate(expected, evidence, raw) == b"")
                return "already_closed"
            suffix = gate(expected, evidence, raw)
            if suffix is None:
                return "hold"
            if stop == "before":
                return "interrupted"
            if (evidence != expected_bytes or get(work) != raw or
                    proof(stop == "changed_before") != evidence):
                return "changed"
            if limit is not None:
                check(limit <= len(suffix))
            output = suffix if limit is None else suffix[:limit]
            if output:
                # Never open an absent or replaced working copy for append.
                check(work.is_file() and work.resolve() == work and work.stat().st_nlink == 1)
                with work.open("ab") as f:
                    if f.write(output) != len(output):
                        return "short_write"
                    f.flush()
                    if stop == "before_sync":
                        return "interrupted"
                    os.fsync(f.fileno())
            if limit is not None or stop == "after_sync":
                return "interrupted"
            # After an interruption following a full write, synchronize on reopening too.
            if not output:
                with work.open("r+b") as f:
                    os.fsync(f.fileno())
            retained = get(work)
            if retained != raw + suffix or proof(stop == "changed_after") != evidence:
                return "changed"
            if gate(expected, evidence, retained) != b"":
                return "hold"
            if stop == "before_clear":
                return "interrupted"
            if get(work) != retained or proof(stop == "changed_after_read") != expected_bytes:
                return "changed"
            pending = False
            return "closed_interruption" if stop == "after_clear" else "closed"

        for mode, count in ((interrupt, cut), ("", None), ("", None)):
            old = get(work)
            try:
                status = "locked" if disputed else step(mode, count)
            except OSError:
                status = "io_error"
                pending = True
            if status in ("changed", "short_write", "io_error"):
                # A contradictory witness cannot silently revert to the original snapshot.
                disputed = True
            new = get(work)
            check(get(before) == initial and get(witness) == snapshot, "original evidence changed")
            check((old is None and new is None) or (old is not None and new.startswith(old)),
                  "prior bytes overwritten")
            if not pending:
                check(gate(expected, snapshot, new) == b"", "invalid completion")
            readings.append(Reading(status, pending, sha(new) if new is not None else None,
                                    len(new or b"") - len(old or b"")))
        return readings, get(work)
