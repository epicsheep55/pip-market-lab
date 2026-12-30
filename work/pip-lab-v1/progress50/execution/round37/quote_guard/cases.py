"""Synthetic attempt lifecycle only. Read the research seed and no app modules."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path

s = run_path(str(Path(__file__).resolve().parents[1] / "seed.py"))
V, L, C, X = "Raydium", "Raydium CLMM", "Raydium CP", "Pump.fun Amm"


def bridges(leg):
    return [h["swapInfo"] for h in leg["routePlan"] if h["swapInfo"]["ammKey"] != s["P"]]


def cases():
    # Repeat B with differing labels across records, deliberately including a
    # return to an earlier label. No accumulator may outlive an individual pair.
    for name, label in (("first", V), ("second", L), ("third", C), ("reset", V)):
        row = s["seed"]("fresh_" + name, "keep", "consistent", "Independent pair reuses a pool key")
        for side in ("buy", "sale"):
            bridges(row[side])[0]["label"] = label
        yield row

    for side in ("buy", "sale"):
        other = "sale" if side == "buy" else "buy"
        for split in (False, True):
            for outcome in ("clean", "conflict", "repeat"):
                tag = side + ("_split_" if split else "_single_") + outcome
                expect, kind, reason = {
                    "clean": ("keep", "consistent", "Only the accepted replacement labels count"),
                    "conflict": ("hold", "contradiction", "Accepted replacement conflicts with its partner"),
                    "repeat": ("hold", "original_hold", "Replacement also fails the original bridge check"),
                }[outcome]
                row = s["seed"](tag, expect, kind, reason)
                # A balanced unsupported bridge gets rejected before metadata.
                # In a split the first portion also leaves a tempting stale V.
                prior = s["leg"](int(row[side]["inAmount"]), side == "buy", split=split)
                pieces = bridges(prior)
                pieces[0]["label"] = V
                pieces[-1]["label"] = X
                row["prior_" + side] = prior
                bridges(row[side])[0]["label"] = X if outcome == "repeat" else C
                bridges(row[other])[0]["label"] = V if outcome == "conflict" else C
                yield row
        # Detect a leftover hold or overwritten key after the failed attempts.
        row = s["seed"](side + "_after_hold", "keep", "consistent", "A failed pair leaves no state")
        for leg in ("buy", "sale"):
            bridges(row[leg])[0]["label"] = L
        yield row


def verify():
    # Use the prior research isolation harness only in this standalone check.
    old = run_path(str(Path(__file__).resolve().parents[2] / "round35/guard.py"))
    decoder = old["DECODE"]
    mismatch = decoder.__globals__["_BridgeMismatch"]
    rejected_count = 0
    rows = list(cases())
    original = deepcopy(rows)
    assert len({r["id"] for r in rows}) == len(rows) == 18
    for row in rows:
        assert row["buy"]["otherAmountThreshold"] == row["sale"]["inAmount"]
        prior = [(side, row["prior_" + side]) for side in ("buy", "sale") if row["prior_" + side]]
        assert len(prior) <= 1
        for side, rejected in prior:
            assert all(rejected[k] == row[side][k] for k in ("inputMint", "outputMint", "inAmount", "outAmount"))
            assert bridges(rejected)[-1]["label"] == X
            assert sum(h["bps"] for h in rejected["routePlan"]) == 20000
            src, dst = (s["U"], s["T"]) if side == "buy" else (s["T"], s["U"])
            amount = row["quantity"] if side == "buy" else int(row["buy"]["otherAmountThreshold"])
            try:
                decoder(old["NS"](**row["candidate"]), rejected, src, dst, amount)
            except mismatch as error:
                assert str(error) == "unsupported SOL bridge" and not error.clmm_detour
                rejected_count += 1
            else:
                raise AssertionError(row["id"])
        left, right = [bridges(row[leg])[0]["label"] for leg in ("buy", "sale")]
        expected = "original_hold" if X in (left, right) else "consistent" if left == right else "contradiction"
        assert row["kind"] == expected and (row["expect"] == "keep") == (expected == "consistent")
        final = old["audit"](row["candidate"], row["buy"], row["sale"], row["quantity"])
        assert final["original_pair"] == (expected != "original_hold")
        assert final["retained_pair"] == (expected == "consistent")
        for _, rejected in prior:
            bridges(rejected)[0]["label"] = "discarded"
    assert rejected_count == 12 and list(cases()) == original
    assert all(r[k] == old[k] for r, old in zip(rows, original) for k in ("buy", "sale"))
    print(f"{rejected_count} prior bridge mismatches, {len(rows)} lifecycle fixtures checked, "
          f"{sum(r['expect'] == 'keep' for r in rows)} keep, "
          f"{sum(r['expect'] == 'hold' for r in rows)} hold")


if __name__ == "__main__":
    verify()
