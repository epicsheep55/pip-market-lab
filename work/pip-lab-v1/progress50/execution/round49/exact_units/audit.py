"""Offline raw-unit checks on invented quote pairs."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
FIXTURE = HERE.parents[1] / "round47/exact_units/audit.py"
assert sha256(FIXTURE.read_bytes()).hexdigest() == "73f921d74655759f54bfeadac8dc2b5befc4c0a0d3e17728418389a613c4f520"
factory = runpy.run_path(str(FIXTURE))["factory"]
MAX = 2**64 - 1


def _wire(q):
    return json.dumps(q, separators=(",", ":"), allow_nan=False).encode("ascii")


def _output(q, gross, minimum, bps):
    q["outAmount"] = q["routePlan"][-1]["swapInfo"]["outAmount"] = str(gross)
    q["otherAmountThreshold"] = str(minimum)
    q["slippageBps"] = bps


def _input(q, amount):
    q["inAmount"] = q["routePlan"][0]["swapInfo"]["inAmount"] = str(amount)


def _valid(gross, minimum, bps):
    # Reported minimum must be within a strict single-unit rounding error,
    # while the independent 75-bp lower bound always applies.
    return (1 <= minimum <= gross <= MAX and 0 <= bps <= 75 and
            400*minimum >= 397*gross and
            abs(10000*minimum - gross*(10000-bps)) < 10000)


def _boundaries():
    for gross, bps in ((1, 74), (133, 74), (134, 74), (10_000, 74), (10_001, 74),
                       (10_001, 75), (10_001, 76), (2**53+1, 74), (MAX, 74),
                       (MAX, 0), (MAX+1, 0)):
        floor = gross*(10000-bps)//10000
        for minimum in range(max(0, floor - 1), floor + 3):
            yield gross, minimum, bps


def _resize(t, side, gross, minimum, bps):
    c = t["candidates"][-1]
    event = t["events"][c[side]]
    q = json.loads(event["body"])
    _output(q, gross, minimum, bps)
    event["body"] = _wire(q)
    if side == "buy":
        c["tokens"] = minimum
        sale = t["events"][c["sale"]]
        q = json.loads(sale["body"])
        _input(q, minimum)
        sale["raw"] = minimum
        sale["body"] = _wire(q)
    else:
        c["back"] = minimum


def check(fixture, seal, review):
    # Compare the independent fixture factory's amounts without assuming its pool identities.
    prior = factory("v4")
    t = fixture()
    for idx, side in ((4, "retry"), (5, "sale")):
        q = json.loads(t["events"][idx]["body"])
        for k in ("inAmount", "outAmount", "otherAmountThreshold", "slippageBps"):
            assert q[k] == prior[side][k]
    counts = Counter()

    def probe(row, expected, group):
        out = review(row, seal(row))
        assert out["calls"] == out["delay_ms"] == 0
        assert ("C" in out["kept"]) is expected, (group, expected, out)
        assert ("C" in out["held"]) is not expected, (group, out)
        assert out["kept"] == (["A", "B", "C"] if expected else ["A", "B"]), (group, out)
        counts[group + ("_kept" if expected else "_held")] += 1

    probe(t, True, "original")
    for side in ("buy", "sale"):
        for g, m, b in _boundaries():
            row = fixture()
            _resize(row, side, g, m, b)
            probe(row, _valid(g, m, b), side + "_threshold")

    # Each independent mismatch changes a fresh synthetic original, then takes a new seal.
    for side, idx, expected in (("buy", 4, 500000), ("sale", 5, 992600)):
        for change in (-1, 1):
            for field in ("receipt", "request", "response", "hop", "coherent_leg"):
                row = fixture()
                event = row["events"][idx]
                q = json.loads(event["body"])
                wrong = expected + change
                if field == "receipt":
                    row["candidates"][-1]["principal" if side == "buy" else "tokens"] = wrong
                if field in ("request", "coherent_leg"):
                    event["raw"] = wrong
                if field in ("response", "coherent_leg"):
                    q["inAmount"] = str(wrong)
                if field in ("hop", "coherent_leg"):
                    q["routePlan"][0]["swapInfo"]["inAmount"] = str(wrong)
                event["body"] = _wire(q)
                probe(row, False, side + "_mismatch")

    for invalid in (1000000, int(prior["first"]["otherAmountThreshold"])):
        row = fixture()
        row["candidates"][-1]["tokens"] = row["events"][5]["raw"] = invalid
        q = json.loads(row["events"][5]["body"])
        _input(q, invalid)
        row["events"][5]["body"] = _wire(q)
        probe(row, False, "replaced_lot")
    for side, idx, valid in (("buy", 4, 500000), ("sale", 5, 992600)):
        for value in (str(valid).zfill(7), valid, float(valid), True, str(MAX+1), "0"):
            row = fixture()
            event = row["events"][idx]
            q = json.loads(event["body"])
            q["inAmount"] = value
            event["body"] = _wire(q)
            probe(row, False, "raw_form")
    for shift in (-1, 1):
        row = fixture()
        row["candidates"][-1]["back"] += shift
        probe(row, False, "sale_receipt")
    return dict(checks=sum(counts.values()), counts=dict(counts), entry=500000, minimum_lot=992600,
                minimum_return=486374, max_uint64=str(MAX), calls=0, delay_ms=0)
