"""Synthetic whole-unit fee boundaries, with one charged leg per pair."""
from collections import Counter
from copy import deepcopy
from fractions import Fraction
from math import ceil
from pathlib import Path
import runpy

seed = runpy.run_path(str(Path(__file__).resolve().parents[1] / "seed.py"))["seed"]


def fee(base, bps):
    return int(Fraction(base * bps, 10_000))


def output(q, value):
    q["outAmount"] = str(value)
    q["otherAmountThreshold"] = str(ceil(Fraction(value * (10000 - q["slippageBps"]), 10000)))


def changed(row, suffix, reason, kind="original_hold"):
    return dict(deepcopy(row), id=row["id"] + "_" + suffix, expect="hold", kind=kind, reason=reason)


def cases():
    edges = [(0, 500000), (333, 499999)]
    for rate, base in ((100, 100), (1, 500000), (100, 480000)):
        edges.extend((rate, base + i) for i in (-1, 0, 1))
    for side in ("buy", "sale"):
        incoming = side == "buy"
        for rate, base in edges:
            charge = fee(base, rate)
            row = seed(f"{side}_{rate}_{base}", "keep", "consistent",
                       "One exact input deduction" if incoming else "One exact output deduction",
                       quantity=base if incoming else 500000)
            q = row[side]
            mint = q["inputMint" if incoming else "outputMint"]
            q.update(feeBps=rate, feeMint=mint,
                     platformFee=dict(feeBps=rate, feeMint=mint, amount=str(charge)))
            hops = q["routePlan"]
            if incoming:
                hops[0]["swapInfo"]["inAmount"] = str(base - charge)
            else:
                hops[-1]["swapInfo"]["outAmount"] = str(base)
                output(q, base - charge)
            yield row

            if (rate, base) not in {(0, 500000), (100, 99), (100, 100), (1, 500000), (333, 499999)}:
                continue
            for delta, tag in ((1, "plus"), (-1, "minus")):
                if charge + delta >= 0:
                    z = changed(row, "declared_" + tag, "Explicit amount differs by one raw unit", "contradiction")
                    z[side]["platformFee"]["amount"] = str(charge + delta)
                    yield z
                z = changed(row, "net_" + tag, "Routed debit or final return differs by one raw unit")
                if incoming:
                    z[side]["routePlan"][0]["swapInfo"]["inAmount"] = str(base - charge + delta)
                else:
                    output(z[side], base - charge + delta)
                yield z

            if charge:
                z = changed(row, "twice", "Both endpoints reduced despite one fee")
                leg = z[side]
                if incoming:
                    gross = int(leg["outAmount"])
                    output(leg, gross - fee(gross, rate))
                    replacement = leg["otherAmountThreshold"]
                    z["sale"]["inAmount"] = replacement
                    z["sale"]["routePlan"][0]["swapInfo"]["inAmount"] = replacement
                else:
                    raw = int(leg["inAmount"])
                    leg["routePlan"][0]["swapInfo"]["inAmount"] = str(raw - fee(raw, rate))
                yield z


if __name__ == "__main__":
    rows = list(cases())
    assert len({r["id"] for r in rows}) == len(rows)
    for r in rows:
        assert r["buy"]["otherAmountThreshold"] == r["sale"]["inAmount"]
        side = r["id"].split("_")[0]
        q = r[side]
        hops = q["routePlan"]
        raw, gross = int(q["inAmount"]), int(hops[-1]["swapInfo"]["outAmount"])
        debited, credited = int(hops[0]["swapInfo"]["inAmount"]), int(q["outAmount"])
        x, y = raw - debited, gross - credited
        rate = q["feeBps"]
        # Independent floor check by integer inequalities. Only one endpoint may shrink.
        valid = (y == 0 and x*10000 <= raw*rate < (x+1)*10000 if side == "buy" else
                 x == 0 and y*10000 <= gross*rate < (y+1)*10000)
        declared = int(q["platformFee"]["amount"]) == x + y
        assert (valid and declared) == (r["expect"] == "keep"), r["id"]
        assert valid == (r["kind"] != "original_hold"), r["id"]
    print(len(rows), "synthetic pairs", dict(Counter(r["kind"] for r in rows)))
