"""Disk reproduction of the old completion parser on exclusively synthetic markers."""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from controls import HERE, PINS, check, publish, sha, verify
from model import bundle, marker


def prior_end(path, i, newline):
    """Equivalent final 4096-byte framing and two-field comparison, below rotation size."""
    current = json.loads(marker(i))
    previous = {}
    try:
        with path.open("rb") as source:
            source.seek(max(0, source.seek(0, os.SEEK_END) - 4096))
            lines = source.read().splitlines()
        if lines:
            previous = json.loads(lines[-1])
        if previous.get("signature") != current["signature"]:
            with path.open("a", encoding="utf-8", newline=newline) as f:
                f.write(marker(i).decode("ascii") + "\n")
        elif previous.get("event") != current["event"]:
            return "hold"
        return "clear"
    except (ValueError, AttributeError):
        return "hold"


def run():
    verify()
    summary = {}
    witnesses = {}
    # The artificial event markers are smaller than the earlier PIP-43 examples.
    first = marker(1)
    for style, newline in (("lf", "\n"), ("crlf", "\r\n")):
        term = newline.encode("ascii")
        original = first+term
        passed = []
        delayed = []
        outcomes = []
        with TemporaryDirectory(dir=HERE) as d:
            for cut in range(len(original)+1):
                start = original[:cut]
                p = Path(d) / f"example-{cut}.part"
                with p.open("xb") as f:
                    f.write(start)
                trace = [prior_end(p, 1, newline)]
                if trace[0] == "clear":
                    passed.append(cut)
                    trace.extend((prior_end(p, 2, newline), prior_end(p, 3, newline)))
                    if trace[-1] == "hold":
                        delayed.append(cut)
                        merged = p.read_bytes()
                        check(merged == first + marker(2) + term)
                        check(prior_end(p, 3, newline) == "hold" and p.read_bytes() == merged)
                        witnesses[style] = dict(original_hex=start.hex(), merged_hex=merged.hex(),
                                                booked_through=bundle(3)["book"][-1], third_pending=True)
                after = p.read_bytes()
                check(after.startswith(start) and (trace[0] == "clear" or after == start))
                outcomes.append([cut, sha(start), trace, sha(after)])
        check(passed == [0]+list(range(len(first), len(original)+1)) and delayed == [len(first)])
        summary[style] = dict(prefixes=len(outcomes), immediate_holds=len(outcomes)-len(passed),
                              initially_clear=passed, later_hold=delayed)
        witnesses[style]["prefix_result_digest"] = sha(json.dumps(outcomes, separators=(",", ":")).encode())
    return dict(summary=summary, pins=PINS, markers=[marker(i).hex() for i in range(1, 5)],
                files={s: sha((HERE/s).read_bytes()) for s in ("controls.py", "original.py")},
                examples=witnesses)


if __name__ == "__main__":
    publish("Original.json", run())
