"""Isolated timing challenge. Study only, no app or service imports."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

H = Path(__file__).resolve().parent
M = 1000000
SUBJECT = H.parent / "before-publication.py.txt"
PIN = "3e75b92deb07b81a03ba9599dc39509c6f12f8bd1d48be4735a45ff33b715ce0"


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def timeline(p):
    first = sorted(("market", "migration"), key=lambda k: p[k + "_us"])
    out = [(key, p[key + "_us"]) for key in first + ["scan", "phase"]]
    for leg in p["legs"]:
        out.extend((leg["side"] + "." + stage, t) for stage, t in leg["events"])
    out.extend((key, p[key + "_us"]) for key in ("finish", "review", "publish"))
    return out


def subject_cases(example):
    # No clock or elapsed-time helpers from the subject are used here.
    def record(name, v, marker=None, delta=0):
        entries = dict(timeline(v))
        order = ["market", "migration", *list(entries)[2:]]
        v["monotonic_us"] = [[k, entries[k] + 3*M + (delta if marker == k else 0)] for k in order]
        return name, v

    for delta in (-1, 0, 1):
        p = example()
        p["publish_us"] = p["scan_us"] + 30*M + delta
        for leg in p["legs"]:
            leg["expires_us"] = 60*M
        yield record("publication_%+d" % delta, p)
    for younger in ("migration", "market"):
        for delta in (0, 1):
            p = example()
            for key in ("scan", "phase", "finish", "review", "publish"):
                p[key + "_us"] += 100*M
            for leg in p["legs"]:
                for row in leg["events"]:
                    row[1] += 100*M
                leg["expires_us"] += 100*M
            older = "market" if younger == "migration" else "migration"
            p[older + "_us"] = p["publish_us"] - 90*M
            p[younger + "_us"] = p["scan_us"] - 2*M
            yield record("earlier_%s_%+d" % (younger, delta), p, younger, delta)
    for delta in (0, 1):
        p = example()
        p.update(finish_us=20*M, review_us=20*M+100000, publish_us=20*M+200000)
        yield record("interior_%+d" % delta, p, "buy.route_checked", delta)


def separate_clock_reading(p):
    marks = timeline(p)
    a = dict(marks)
    b = dict(p["monotonic_us"])
    # Wall elapsed plus only the positive increments in separation. Equivalent
    # to adding the longer duration across the clocks on each adjacent interval.
    def charge(first, last):
        names = list(a)
        selected = names[names.index(first):names.index(last)+1]
        offsets = [b[k] - a[k] for k in selected]
        need(all(a[y] >= a[x] and b[y] >= b[x] for x, y in zip(selected, selected[1:])), "order")
        return a[last] - a[first] + sum(max(y - x, 0) for x, y in zip(offsets, offsets[1:]))
    oldest = marks[0][0]
    return dict(cycle_review=charge("scan", "review"), cycle_publication=charge("scan", "publish"),
                source_as_anchor=max(a["scan"] - a[oldest], b["scan"] - b[oldest])
                                 + charge("scan", "publish"),
                source_as_consecutive=charge(oldest, "publish"),
                pair=charge("buy.sent", "finish"))


def run(path=SUBJECT):
    need(sys.version_info[:2] == (3, 12), "Use Python 3.12")
    digest = sha256(path.read_bytes()).hexdigest()
    need(path != SUBJECT or digest == PIN, "Reader changed")
    need(sha256((H / "revision2.py.txt").read_bytes()).hexdigest() == PIN, "Independent snapshot changed")
    r = runpy.run_path(str(path))
    rows = {}
    for name, packet in subject_cases(r["example"]):
        clone = deepcopy(packet)
        elapsed = separate_clock_reading(packet)
        # A fingerprint of each invented packet isolates the time check.
        result = r["review"](packet, r["fingerprint"](packet))
        need(packet == clone and not any(v for k, v in result.items() if k != "result"), "boundary")
        rows[name] = dict(elapsed_microseconds=elapsed, result=result["result"])
    if path == SUBJECT:
        need(len(rows) == 9 and rows["interior_+1"]["result"] == "fixed_finish", "inside")
        need(all(row["result"] == "synthetic_match" for name, row in rows.items()
                 if name != "interior_+1"), "original controls")
    return dict(reader_sha256=digest, script_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                plan_sha256=sha256((H / "ClockPlan.md").read_bytes()).hexdigest(),
                rows=rows, new_observations=0, authority=False, official_credit=0)


if __name__ == "__main__":
    value = run()
    content = (json.dumps(value, indent=2, sort_keys=True) + "\n").encode("ascii")
    if sys.argv[1:] == ["check"]:
        need((H / "Clocks.json").read_bytes() == content, "Receipt mismatch")
        print({k: v["result"] for k, v in value["rows"].items()})
    elif not sys.argv[1:]:
        sys.stdout.buffer.write(content)
    else:
        raise SystemExit("Use no arguments or check")
