"""Repeat the offline calendar challenge against a write-once receipt."""
import hashlib
import json
import sys
from datetime import date
from pathlib import Path
import unittest

FOLDER = Path(__file__).resolve().parent
sys.path.insert(0, str(FOLDER))
import test_sessions as tests
from sessions import FIRST, LAST, sessions


def digest(b):
    return hashlib.sha256(b).hexdigest()


def snapshot():
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(tests.CalendarChecks)
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    if not result.wasSuccessful() or result.testsRun != 8 or result.skipped:
        raise RuntimeError("Calendar tests failed or incomplete")
    days = sessions(FIRST, LAST)
    return {
        "method": "Expected NYSE and Nasdaq daily sessions, including shortened days",
        "exchange_observations": 0,
        "remote_requests": 0,
        "start": FIRST.isoformat(),
        "end": LAST.isoformat(),
        "test_methods": result.testsRun,
        "interior_2024_single_deletions": len(sessions(date(2024, 1, 1), date(2024, 12, 31))) - 2,
        "sessions": len(days),
        "annually": {str(y): sum(t.year == y for t in days) for y in range(FIRST.year,LAST.year + 1)},
        "session_yyyy_mm_dd_lf_sha256": digest("".join(f"{d}\n" for d in days).encode("ascii")),
        "files": {f: digest((FOLDER / f).read_bytes())
                  for f in ("sessions.py","test_sessions.py","Plan.md","README.md","verify.py")},
    }


if __name__ == "__main__":
    if (not __debug__ or sys.version_info[:2] != (3,12) or not sys.dont_write_bytecode or
            sys.argv[1:] not in (["freeze"], ["check"])):
        raise SystemExit("Use Python 3.12 -B and freeze or check")
    receipt = FOLDER / "Calendar.json"
    raw = (json.dumps(snapshot(), indent=2, sort_keys=True) + "\n").encode("ascii")
    if sys.argv[1] == "freeze":
        with receipt.open("xb") as out:
            out.write(raw)
    if receipt.read_bytes() != raw:
        raise RuntimeError("Calendar receipt differs")
    print("Verified Calendar.json", digest(raw))
