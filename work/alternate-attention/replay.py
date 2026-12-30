"""Offline DEX history diagnostic. Print aggregate counts only.

Usage from work/pip-signal-research with its dependencies installed:
  python -B ../alternate-attention/replay.py
"""
from __future__ import annotations

import json
import statistics
import sys
from collections import Counter
from datetime import UTC, datetime
from itertools import groupby
from pathlib import Path
from types import SimpleNamespace

if __name__ == "__main__":
    # Locate the source copy, never import the running scanner.
    stage = Path(__file__).resolve().parents[1] / "pip-signal-research"
    assert (stage / "data" / "migration.py").is_file()
    sys.path.insert(0, str(stage))

from pool_stability import PoolStability

ROOT = Path(__file__).resolve().parents[2] / "outputs" / "crypto_consensus" / "runtime" / "mainnet"
START = datetime(2026, 12, 24, tzinfo=UTC).timestamp()
KEYS = "source mint pair dex_id quote_mint price liquidity_usd observed_at".split()


def rows():
    seen = set()
    for p in sorted(ROOT.glob("decisions*.jsonl")):
        if not p.is_file() or p.is_symlink():
            continue
        with p.open(encoding="utf-8") as f:
            for line in f:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                e, at, cycle = row.get("evidence"), row.get("at"), row.get("cycle")
                if (row.get("source") != "live" or not isinstance(e, dict)
                        or type(at) not in (int, float) or type(cycle) is not int
                        or not 700 <= cycle <= 2124 or not START <= at < START + 86400):
                    continue
                key = (cycle, e.get("mint"))
                if key in seen:
                    raise ValueError("Duplicate cycle and mint. Verify journal rotation.")
                seen.add(key)
                yes = {v["agent"] for v in row["votes"] if v["vote"] == "YES"}
                quote = SimpleNamespace(**{k: e.get(k) for k in KEYS})
                yield at, cycle, quote, row["yes"], bool(row["vetoes"]), yes


def replay():
    series = PoolStability()
    for _, batch in groupby(sorted(rows(), key=lambda x: x[0]), key=lambda x: x[1]):
        batch = list(batch)
        tick = max(x[0] for x in batch)
        series.update([x[2] for x in batch], tick)
        for _, cycle, quote, score, vetoed, approvals in batch:
            yield SimpleNamespace(cycle=cycle, mint=quote.mint, score=score,
                                  vetoed=vetoed, approvals=approvals, reading=series.read(quote, tick))


def summary(dataset):
    return {
        "n": len(dataset),
        "mints": len({x.mint for x in dataset}),
        "ready": sum(x.reading.ready for x in dataset),
        "stable": sum(x.reading.stable for x in dataset),
        "positive": sum(x.reading.passed for x in dataset),
        "positive_mints": len({x.mint for x in dataset if x.reading.passed}),
    }


def main():
    data = list(replay())
    ready = [x for x in data if x.reading.ready]
    print(json.dumps({
        "cohort_matches_original_size": len(data) == 3755,
        "all": summary(data),
        "eights": summary([x for x in data if x.score == 8]),
        "veto_free": summary([x for x in data if not x.vetoed]),
        "first": summary([x for x in data if x.cycle <= 1400]),
        "second": summary([x for x in data if x.cycle > 1400]),
        "reasons": Counter(x.reading.reason for x in data),
        "median_raw": statistics.median(x.reading.raw_drawdown_pct for x in ready) if ready else None,
        "median_adjusted": statistics.median(x.reading.adjusted_drawdown_pct for x in ready) if ready else None,
        "raw_over_two_adjusted_within_two": sum(
            x.reading.raw_drawdown_pct > 2 >= x.reading.adjusted_drawdown_pct for x in ready),
        "positive_with_other_checks": {
            role: sum(role in x.approvals and x.reading.passed for x in ready)
            for role in ("SNIPER_EXEC", "VOLUME_ANALYST", "WHALE_TRACKER",
                         "LIQUIDITY_WARDEN", "RUG_GUARD", "MACRO_CHIEF")},
    }, indent=2))


if __name__ == "__main__":
    main()
