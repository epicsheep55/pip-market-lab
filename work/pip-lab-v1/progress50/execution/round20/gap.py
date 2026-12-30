"""What if a local update disappears before its independent acknowledgement?"""
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from test_reconcile import a, BUY, GAIN, NAME
sys.path.pop(0)


def gap(sale):
    with tempfile.TemporaryDirectory(dir=HERE) as folder:
        b = a.r.issue(Path(folder).resolve())
        if sale:
            a.enter(b, a.snapshot(b), NAME, BUY)
        held = a.snapshot(b)  # Never modified or replaced.
        files = a.r.paths(b.root)
        previous = [f.read_bytes() for f in files]
        if sale:
            assert a.exit_attempt(b, held, NAME, None)["state"] == "unresolved"
        else:
            assert a.enter(b, held, NAME, BUY)["state"] == "pending"
        # No new independent acknowledgement. Divergence blocks while visible.
        try:
            a.read(b, held)
        except a.Conflict:
            pass
        else:
            raise AssertionError("visible divergence allowed")
        for f, original in zip(files, previous, strict=True):
            f.write_bytes(original)
        assert a.snapshot(b) == held
        if sale:
            assert a.exit_attempt(b, held, NAME, GAIN)["credit"] == 615483900
            return "unacknowledged missing sale replaced"
        assert a.enter(b, held, "other", BUY)["state"] == "pending"
        return "unacknowledged purchase repeated"


if __name__ == "__main__":
    print(json.dumps(dict(unchanged_receipt=True, visible_divergence_blocked=True,
                          limits=[gap(False),gap(True)], synthetic_only=True, unseen=0), indent=2))
