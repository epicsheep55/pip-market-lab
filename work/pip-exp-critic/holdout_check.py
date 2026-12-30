"""Read only archived public data. All estimates below are paper diagnostics."""
from __future__ import annotations

import argparse
import json
import math
from datetime import datetime
from decimal import Decimal as D
from pathlib import Path
from statistics import median

REQUIRED = frozenset({"MACRO_CHIEF", "RUG_GUARD", "POSITION_SIZER",
                      "EXIT_MANAGER", "LIQUIDITY_WARDEN", "MIGRATION", "SNIPER_EXEC"})
REMOVED = frozenset({"X_SENTIMENT", "TG_SCANNER", "DEV_WATCHER"})
FLOW = frozenset({"VOLUME_ANALYST", "WHALE_TRACKER"})
MICRO = 10**6


def check(test, message):
    if not test:
        raise ValueError(message)


def first(rows, *, per_mint=False, horizon=900):
    """Greedy chronological selection, without looking at exit economics."""
    check(type(horizon) is int and horizon > 0, "Bad horizon")
    free = {}
    for r in sorted(rows, key=lambda r: (r["at"], r["mint"], r["cycle"])):
        key = r["mint"] if per_mint else "one portfolio"
        if r["at"] >= free.get(key, 0):
            yield r
            free[key] = r["at"] + horizon


def sign_diagnostic(paired_block_deltas, tests=1):
    """Exact one-sided sign tail under independent, equiprobable non-tied signs.

    Inputs are paired block P&L differences in integer micro-USDC, in time order.
    Keep ties. Missing or unresolved quantities are not valid observations.
    'tests' counts all variants/comparisons assessed on the same holdout.
    """
    deltas = list(paired_block_deltas)
    check(type(tests) is int and tests >= 1, "Specify a positive comparison count")
    check(all(type(x) is int for x in deltas), "Missing or invalid block P&L")
    n = sum(x != 0 for x in deltas)
    wins = sum(x > 0 for x in deltas)
    tail = sum(math.comb(n, k) for k in range(wins, n + 1)) / (1 << n) if n else None
    return dict(blocks=len(deltas), non_tied=n, wins=wins, tests=tests,
                net_micro=sum(deltas), excluding_best_micro=sum(deltas) - max(deltas, default=0),
                sign_p=tail, adjusted_p=min(1.0, tests * tail) if n else None,
                min_all_positive_blocks=(20 * tests - 1).bit_length())


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), parse_float=D)


def eligible(row):
    votes = row["yes"]
    check(len(set(votes)) == len(votes) and set(votes) <= REQUIRED | REMOVED | FLOW,
          "Duplicate or unknown vote")
    retained = set(votes) - REMOVED
    # An oracle grants every new vote. This is an upper bound on counted rows.
    return REQUIRED <= retained and bool(FLOW & retained) and len(retained) + 3 >= 10


def load_series(directory, row, tag):
    arc = read(directory / (row["pair"] + "-1m-" + tag + ".json"))
    check(arc["interval"] == 1 and (arc["pair"], arc["mint"], arc["quote"], arc["venue"])
          == (row["pair"], row["mint"], row["quote_mint"], row["dex_id"]), "Wrong market")
    bars = {}
    for t, o, h, low, c, volume in arc["bars"]:
        check(type(t) is int and t % 60 == 0 and t not in bars and t + 60 <= arc["fetched_at"]
              and 0 < low <= min(o, c) <= max(o, c) <= h and volume > 0, "Bad archived bar")
        bars[t] = D(c)
    return bars


def modeled_change(row, close):
    """Replicate the prior model independently, in USDC. Never an observed sale."""
    check(row["amount"] * MICRO == row["entry_quote_raw"] and row["price"] > 0
          and row["fee"] > 0 and row["return_quote_raw"] > 0, "Bad quote or mark")
    if close is None:
        return None
    proceeds = D(row["return_quote_raw"]) * close / row["price"] / MICRO
    return proceeds - row["amount"] - 2 * row["fee"]


def public_exit(row, start, mark):
    """Exact-quantity public quote under the archived timing rule, before deposits."""
    check(start["kind"] == "scanner" and start["cycle"] == row["cycle"]
          and start["mint"] == row["mint"] and start["pool"] == row["pair"]
          and start["at"] == row["quote_at"] and start["quantity"] == row["tokens_quote_raw"]
          and start["usdc"] == row["entry_quote_raw"] and start["initial"] == row["return_quote_raw"],
          "Quote does not belong to this review")
    check(mark["mint"] == row["mint"] and mark["cycle"] == row["cycle"]
          and mark["horizon"] in {300, 900}, "Wrong observation")
    if mark["status"] != "observed":
        return None
    check(0 <= mark["at"] - start["at"] - mark["horizon"] <= 45
          and mark["input_raw"] == row["tokens_quote_raw"] and 0 <= mark["impact"] <= 1
          and type(mark["raw"]) is int and mark["raw"] > 0, "Invalid exit terms")
    return D(mark["raw"] - start["usdc"]) / MICRO - 2 * row["fee"]


def audit(directory):
    rows = []
    series = {}
    keys = set()
    for name, summary, tag in (("baseline", "fixed-summary", "a"), ("later", "later-summary", "c")):
        data = read(directory / (name + ".json"))
        meta = read(directory / (summary + ".json"))
        check(len(data) == meta["total"]["reviews"] - meta["total"]["vetoed"],
              "Risk-cleared count does not reconcile")
        for r in data:
            identity = r["mint"], r["cycle"]
            check(identity not in keys and {"RUG_GUARD", "MACRO_CHIEF"} <= set(r["yes"]),
                  "Ambiguous or vetoed data")
            keys.add(identity)
            key = (r["mint"], r["pair"], r["quote_mint"], r["dex_id"], tag)
            if key not in series:
                series[key] = load_series(directory, r, tag)
            anchor = int(r["at"] // 60) * 60
            path = [modeled_change(r, series[key].get(anchor + 60 * i)) for i in range(15)]
            rows.append(r | dict(design=name, path=path, allowed=eligible(r)))
    outer = [r for r in rows if r["allowed"]]
    original = [r for r in rows if r["design"] == "baseline" and len(r["yes"]) == 8]
    design_end = D(str(datetime.fromisoformat(read(directory / "fixed-summary.json")["last"]).timestamp()))
    schedule = list(first(outer))

    def ids(items):
        return [r["cycle"] for r in items]

    def endpoint(items):
        values = [100 * r["path"][-1] / r["amount"] for r in items if r["path"][-1] is not None]
        return dict(reviews=len(items), available=len(values), positive=sum(x > 0 for x in values),
                    best_pct=float(max(values)) if values else None,
                    median_pct=float(median(values)) if values else None)

    positives = [dict(review=r["cycle"], minute=i, elapsed_s=float(int(r["at"] // 60) * 60 + i * 60 - r["at"]),
                      net_usdc=float(pnl), net_pct=float(100 * pnl / r["amount"]))
                 for r in outer for i, pnl in enumerate(r["path"], start=1) if pnl is not None and pnl > 0]
    quotes = []
    for file in sorted(directory.glob("prospective-*.jsonl")):
        starts = {}
        for line in file.read_text(encoding="utf-8-sig").splitlines():
            item = json.loads(line, parse_float=D)
            if item.get("kind") == "scanner":
                key = item["mint"], item["cycle"]
                check(key not in starts, "Duplicate quote origin")
                starts[key] = item
            elif "horizon" in item:
                key = item["mint"], item["cycle"]
                check(key in starts, "Missing quote origin")
                ref = [r for r in rows if (r["mint"], r["cycle"]) == key]
                check(len(ref) == 1, "Unmatched quote")
                gain = public_exit(ref[0], starts[key], item)
                quotes.append(dict(review=item["cycle"], horizon=item["horizon"],
                                   status=item["status"], net_before_deposits_usdc=(
                                       None if gain is None else float(gain))))
    return dict(risk_cleared=endpoint(rows),
                positive_15m_reviews=ids(r for r in rows if (r["path"][-1] or 0) > 0),
                original_8_per_mint=ids(first(original, per_mint=True)), original_8_global=ids(first(original)),
                original_8_immature=ids(r for r in original if r["at"] + 900 > design_end),
                retained_gate_15m=endpoint(outer), retained_reviews=ids(outer),
                retained_by_design={name: endpoint([r for r in outer if r["design"] == name])
                                    for name in ("baseline", "later")},
                complete_15m_paths=sum(None not in r["path"] for r in outer),
                global_15m=endpoint(schedule), global_review_ids=ids(schedule),
                marked_minutes=sum(x is not None for r in outer for x in r["path"]),
                missing_minutes=sum(x is None for r in outer for x in r["path"]),
                positive_minute_marks=positives, public_checks=quotes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample", type=Path, help="Pip-Research-Lab/sample directory")
    args = parser.parse_args()
    print(json.dumps(audit(args.sample), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
