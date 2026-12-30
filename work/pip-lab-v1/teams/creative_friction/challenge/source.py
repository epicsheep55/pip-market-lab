"""PIP-170 critic. Validate the input clock without running a strategy."""
import csv
import hashlib
import json
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent
OLD = HERE.parents[1] / "breezy_check"
INPUTS = HERE.parents[2] / "inputs"
HOUR = 3600
STEP = HOUR * 4


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(name, data):
    dest = HERE / name
    encoded = (json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("ascii")
    if not dest.exists():
        with dest.open("xb") as handle:
            handle.write(encoded)
    if dest.read_bytes() != encoded:
        raise ValueError(f"Difference from sealed file {name}")


def read_inputs():
    assert sys.version_info[:2] == (3, 12) and __debug__
    report = json.loads((OLD / "Receipt.json").read_bytes())
    for name, hashvalue in report["sha256"].items():
        assert digest(OLD / name) == hashvalue
    assert digest(OLD / "Receipt.json") == "279855ac2d128721c3474dccc1c08e439f856cde7ca323c1a5b7e9f33e84e4cb"
    separate = OLD / "review"
    prior = json.loads((separate / "source_checks.json").read_bytes())
    assert digest(separate / "signals.json") == prior["independent_calendar_sha256"]
    assert digest(separate / "reproduce.py") == prior["script_sha256"]
    assert digest(OLD / "Plan.md") == prior["plan_sha256"]
    for name in ["majors.bin", "majors.json"]:
        assert digest(INPUTS / name) == prior["source_sha256"][name]
    meta = json.loads((INPUTS / "majors.json").read_bytes())
    binary = (INPUTS / "majors.bin").read_bytes()
    assert len(binary) == len(meta["symbols"]) * meta["hours"] * 56
    assert meta["start"] + meta["hours"] * HOUR == meta["end"]
    bars = {}
    for token in ("BTC", "ETH"):
        offset = meta["symbols"].index(token + "USDT") * meta["hours"]
        for i in range(meta["hours"]):
            values = struct.unpack_from("<7d", binary, (offset + i) * 56)
            op, hi, lo, cl = values[:4]
            assert 0 < lo <= min(op, cl) <= max(op, cl) <= hi
            bars[(token, meta["start"]+HOUR*i)] = (op, lo, cl)
    with (OLD / "Calendar.csv").open(newline="", encoding="ascii") as f:
        header, *body = csv.reader(f)
    assert header == prior["calendar_columns"]
    rebuilt = json.loads((separate / "signals.json").read_bytes())
    assert len(body) == len(rebuilt) == 8760
    times = list(range(1722470400, meta["end"], STEP))
    assert len(times) == report["unique_decision_times"]
    ready = 0
    leaders, scores = {}, {}
    for i, x in enumerate(times):
        rank, selected = {}, []
        for j, name in enumerate(["BTC", "ETH"]):
            idx = 2*i+j
            r = body[idx]
            assert len(r) == len(header)
            values = [None if v == "" else v if p in (1,2) else float(v) if p == 7 else int(v)
                      for p, v in enumerate(r)]
            assert values == rebuilt[idx] and values[:2] == [x, name]
            if x - 1200*HOUR < meta["start"]:
                assert values[2:] == ["warmup"]+[None]*8
                continue
            _, _, state, count, up, down, score, pct, extreme, qualifies, winner = values
            assert state == "ready" and count == 8 and score == up-down and 0 <= up+down <= 8
            old = bars[name, x-25*HOUR][2]
            last = bars[name, x-HOUR][2]
            assert pct == 100 * ((last-old)/old)
            assert extreme == int(last == max(bars[name, x-HOUR-k*STEP][2] for k in range(60)))
            assert qualifies == int(score >= 5 or (score >= 3 and pct >= -1))
            if qualifies:
                rank[name] = (score, extreme, name == "BTC")
            if winner:
                selected.append(name)
            scores[name, x] = score
            ready += 1
        leaders[x] = max(rank, key=rank.get, default=None)
        assert selected == ([leaders[x]] if rank else [])
    facts = dict(calendar_fields=len(body)*len(header), distinct_decisions=len(times),
                 rows=len(body), warmup_rows=len(body)-ready, ready_rows=ready,
                 leading_times=sum(v is not None for v in leaders.values()),
                 raw_hourly_rows=len(bars), first_epoch=times[0], last_epoch=times[-1],
                 raw_price_sha256=digest(INPUTS/"majors.bin"), code_sha256=digest(Path(__file__)),
                 calendar_sha256=digest(OLD/"Calendar.csv"), old_receipt_sha256=digest(OLD/"Receipt.json"),
                 prior_reconstruction_sha256=digest(separate/"signals.json"),
                 prior_verification_sha256=digest(separate/"source_checks.json"))
    return facts, leaders, scores, bars


if __name__ == "__main__":
    data, *_ = read_inputs()
    save("Calendar.json", data)
    print(data)
