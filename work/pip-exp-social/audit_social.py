"""Summarize two replacement features in the frozen public archive. Offline only."""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict
import json
from pathlib import Path

from social_signals import SLOTS, VERSION, evaluate_history


_PUBLIC = Path(__file__).resolve().parent.parent / "pip-market-archive"
_VETOES = {"MACRO_CHIEF", "RUG_GUARD"}
_ROSTER = _VETOES | set(SLOTS) | {
    "EXIT_MANAGER", "LIQUIDITY_WARDEN", "MIGRATION", "POSITION_SIZER",
    "SNIPER_EXEC", "VOLUME_ANALYST", "WHALE_TRACKER", "DEV_WATCHER",
}


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def records():
    snapshots = [_load(f) for f in sorted(_PUBLIC.glob("*-1m-*.json"))]
    seen = set()
    for name, lo, hi in (("baseline", 700, 2124), ("later", 2125, 2179)):
        for row in _load(_PUBLIC / (name + ".json")):
            if not lo <= row["cycle"] <= hi:
                continue
            key = row["mint"], row["cycle"]
            yes = set(row["yes"])
            if (key in seen or not _VETOES <= yes <= _ROSTER
                    or len(yes) != len(row["yes"])):
                raise ValueError("Ambiguous review or ballot roster")
            seen.add(key)
            result = evaluate_history(row, snapshots)
            base = len(yes - SLOTS.keys())
            scores = {mode: base + sum(getattr(r, mode) == "pass" for r in result.values())
                      for mode in ("state", "replay")}
            yield dict(sample=name, token=row["label"], mint=row["mint"], at=row["at"],
                       cycle=row["cycle"], original=len(yes), **scores,
                       features={k: asdict(v) for k, v in result.items()})


def _counts(rows, mode):
    group = sorted((r for r in rows if r[mode] >= 10), key=lambda r: r["at"])
    anchors = {}
    episodes = []
    for row in group:
        if row["at"] - anchors.get(row["mint"], -900) >= 900:
            anchors[row["mint"]] = row["at"]
            episodes.append(row["cycle"])
    return {
        "score_counts": dict(sorted(Counter(r[mode] for r in rows).items())),
        "at_least_ten_cycles": [r["cycle"] for r in group],
        "first_qualifying_cycle_per_15m_per_mint": episodes,
    }


def summary(rows):
    out = {"reviews": len(rows), "mints": len({r["mint"] for r in rows}),
           "original": _counts(rows, "original")}
    for mode in ("state", "replay"):
        block = _counts(rows, mode)
        for slot in SLOTS.values():
            counts = Counter(r["features"][slot][mode] for r in rows)
            block[slot] = {k: counts[k] for k in ("pass", "fail", "unknown")}
        pairs = [[v[mode] for v in r["features"].values()] for r in rows]
        block["jointly_measured"] = sum("unknown" not in p for p in pairs)
        block["both_pass"] = sum(p == ["pass", "pass"] for p in pairs)
        out[mode] = block
    return out


if __name__ == "__main__":
    data = list(records())
    print(json.dumps({
        "version": VERSION,
        "scope": "Votes only. Later receipts are replay-only. No account, cost or fill inference.",
        "all": summary(data),
        **{s: summary([r for r in data if r["sample"] == s]) for s in ("baseline", "later")},
    }, indent=2, allow_nan=False))
