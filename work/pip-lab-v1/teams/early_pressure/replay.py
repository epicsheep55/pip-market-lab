"""Freeze the reader and replay the historical projections one at a time."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import score
import test_design


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def packed(report):
    return (json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def put(name, body, record):
    path = HERE / name
    content = packed(body)
    if record:
        with path.open("xb") as out:
            out.write(content)
    assert path.read_bytes() == content, "Retain original and inspect the changed output"


def seal(freeze=False):
    score.immutable()
    names = ("Plan.md", "Initial.md", "ranker.py", "moves.py", "score.py", "replay.py",
             "test_design_first.py", "test_design_second.py", "test_design.py")
    manifest = dict(python=sys.version.split()[0], sources={name: sha(HERE / name) for name in names},
                    published={p.relative_to(HERE.parent).as_posix(): pin for p, pin in score.PINS.items()},
                    synthetic=test_design.cases())
    if freeze:
        put("Seal.json", dict(stamp_utc=datetime.now(timezone.utc).isoformat(), manifest=manifest), True)
    path = HERE / "Seal.json"
    assert json.loads(path.read_bytes())["manifest"] == manifest
    return sha(path)


def main(mode):
    frozen = seal(mode == "freeze")
    print("Verified frozen method", frozen, flush=True)
    if mode == "freeze":
        return
    jobs = ("late", "opening", "overlap") if mode in ("record", "verify") else (mode,)
    for label in jobs:
        print("Starting isolated check", label, flush=True)
        result = subprocess.run([sys.executable, "-B", "-I", "-S", str(HERE / "score.py"), label],
                                capture_output=True)
        if result.returncode:
            raise SystemExit(result.stderr.decode("utf-8", errors="replace")[:600])
        data = json.loads(result.stdout)
        assert seal() == frozen
        put(label + ".json", dict(seal=frozen, **data), mode not in ("verify",))
        print("Matched", label, flush=True)


if __name__ == "__main__":
    if (len(sys.argv) != 2 or sys.argv[1] not in ("freeze", "record", "verify", "opening", "late", "overlap")
            or sys.version_info[:2] != (3, 12) or not sys.flags.isolated or not sys.flags.no_site
            or not sys.dont_write_bytecode or not __debug__):
        raise SystemExit("Run with Python 3.12 -B -I -S and verify")
    main(sys.argv[1])
