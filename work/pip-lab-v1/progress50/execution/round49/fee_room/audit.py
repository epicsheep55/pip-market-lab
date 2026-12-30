"""Synthetic completed quote bodies. Check units and declared counts, never prices."""
from collections import Counter
from copy import deepcopy
import json


def _edit(q, mode, claim):
    """Keep both reported amounts, all minimums, and the original sale lot intact."""
    src, dst = q["inputMint"], q["outputMint"]
    first, last = (q["routePlan"][i]["swapInfo"] for i in (0, -1))
    assert first["inputMint"] == src and last["outputMint"] == dst
    raw, out = int(q["inAmount"]), int(q["outAmount"])
    assert int(first["inAmount"]) == raw and int(last["outAmount"]) == out
    bps = 0 if mode in ("zero", "foreign") else 100
    asset = src if mode in ("input", "gross") else dst
    if mode == "foreign":
        asset = first["outputMint"]
        assert asset not in (src, dst)
    if mode == "input":
        amount = raw // 100
        first["inAmount"] = str(raw - amount)
    elif mode in ("output", "gross"):
        amount = out // 99
        assert (out + amount) // 100 == amount
        last["outAmount"] = str(out + amount)
    else:
        amount = 0
    q["feeBps"], q["feeMint"] = bps, asset
    q["platformFee"] = {"feeBps": bps, "feeMint": asset}
    if claim != "absent":
        q["platformFee"]["amount"] = {
            "exact": amount, "digits": str(amount), "short": amount - 1, "over": amount + 1,
            "source": raw // 100, "bool": False, "leading": "0" + str(amount),
            "null": None, "large": 2**64,
        }[claim]


def _variants():
    for mode in ("input", "output"):
        for claim in ("exact", "digits", "absent"):
            yield mode, claim, "keep"
        for claim in ("short", "over"):
            yield mode, claim, "conflicting platform fee amount"
        for claim in ("bool", "leading", "null", "large"):
            yield mode, claim, "invalid platform fee amount"
    yield "zero", "digits", "keep"
    yield "zero", "over", "conflicting platform fee amount"
    yield "foreign", "absent", "invalid platform fee denomination"
    yield "gross", "absent", "keep"
    yield "gross", "exact", "unverified platform fee units"
    yield "gross", "source", "unverified platform fee units"


def check(fixture, seal, review):
    stats = Counter()
    for phase in ("buy", "sale"):
        for mode, claim, reason in _variants():
            trace = fixture()
            target = trace["candidates"][1]
            assert target["id"] == "B" and target["complete"] is True
            event = trace["events"][target[phase]]
            assert event["phase"] == phase and event["candidate"] == "B"
            quote = json.loads(event["body"])
            _edit(quote, mode, claim)
            event["body"] = json.dumps(quote).encode()
            original = deepcopy(trace)
            out = review(trace, seal(trace))
            assert trace == original and out["calls"] == out["delay_ms"] == 0
            expected = ["A","B","C"] if reason == "keep" else ["A","C"]
            assert out["kept"] == expected, (phase, mode, claim, out)
            assert set(out["held"]) == (set() if reason == "keep" else {"B"})
            stats[reason] += 1
    assert stats == {"keep":16, "invalid platform fee denomination":2,
                     "invalid platform fee amount":16, "conflicting platform fee amount":10,
                     "unverified platform fee units":4}
    return dict(cases=sum(stats.values()), preserved=stats["keep"], held=32,
                expected_categories=dict(stats), calls=0, delay_ms=0)


if __name__ == "__main__":
    # Isolate only the two pinned versions' pure predicates using the earlier fixture library.
    from pathlib import Path
    from runpy import run_path
    from types import SimpleNamespace
    kit = run_path(str(Path(__file__).resolve().parents[2] / "round47/exact_units/audit.py"))
    old, strict = (kit["_load"](branch) for branch in ("before", "strict"))
    counts = Counter()
    for phase in ("retry", "sale"):
        for mode, claim, expected in _variants():
            pair = kit["factory"]("v4")
            _edit(pair[phase], mode, claim)
            labels = {}
            reason = "keep"
            for leg in ("retry", "sale"):
                q = pair[leg]
                args = q, q["inputMint"], q["outputMint"], int(q["inAmount"]), int(q["outAmount"])
                for source in (old, strict):
                    source["_route"](SimpleNamespace(**pair["candidate"]), *args)
                try:
                    strict["_screen_metadata"](*args, labels)
                except ValueError as e:
                    assert phase == leg
                    reason = str(e)
            assert reason == expected, (phase, mode, claim, reason)
            counts[reason] += 1
    print(sum(counts.values()), "static route and metadata checks", dict(counts))
