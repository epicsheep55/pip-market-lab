"""PIP-444. Derive whole-day exposure from three closed metadata files only."""
from collections import Counter
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re

LAB = Path(__file__).resolve().parents[3]
PRIOR = "progress50/ideas/round45/"
SNAP = "progress50/ideas/breadth/round2/Note.md"
PIN = "e9455ce3699a1a4546840b73f3c2125b67b16fa7587081580d3cd4cb3fdba549"
HOUR = timedelta(hours=1)
DAY = timedelta(days=1)


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def read(name, pin):
    with (LAB / name).open("rb") as stream:
        raw = stream.read(16385)
    require(len(raw) <= 16384 and sha256(raw).hexdigest() == pin, name)
    return raw.decode("utf-8")


def hours(first, end):
    require(first < end and end - first <= 1000 * DAY, "unexpected interval")
    require(first == first.replace(minute=0, second=0, microsecond=0)
            and (end - first) % HOUR == timedelta(), "fractional hour")
    return {first + i * HOUR for i in range((end - first) // HOUR)}


def check():
    receipt = json.loads(read(PRIOR + "Release.json", PIN))
    meta = json.loads(read(PRIOR + "residual/05.json", receipt["files"]["residual/05.json"]))
    require(receipt["inputs"][SNAP] == meta["inputs"][SNAP], "snapshot lineage")
    note = read(SNAP, receipt["inputs"][SNAP])
    require(receipt["task"] == meta["task"] == "PIP-383"
            and (meta["timezone"], meta["interval"], meta["quote"]) == ("UTC", "1h", "USDT")
            and meta["paired_symbols"] == [s + "USDT" for s in "BNB BTC ETH SOL TAO XRP ZEC".split()],
            "wrong cohort")
    first = datetime.fromisoformat(meta["kucoin"]["first"])
    cutoff = datetime.fromisoformat(meta["binance"]["end_exclusive"])
    end = datetime.fromisoformat(meta["kucoin"]["end_exclusive"])
    require(meta["full"]["end_exclusive"] == meta["binance"]["end_exclusive"]
            and (cutoff - first) // HOUR == meta["shared"]["hours_per_pair"], "paired history")
    binance = hours(datetime.fromisoformat(meta["binance"]["first"]), cutoff)
    kucoin = hours(first, end)

    # Interpret both exclusive bounds as written. Clipping to KuCoin first
    # would discard the last three already-exposed Binance hours.
    require("December 2026 UTC, ends excluded." in note, "snapshot convention")
    spans = re.findall(r"\[([AB])\]\([^)]+\) covers (\d+) Dec (\d+):00 through (\d+) Dec (\d+):00", note)
    require([s[0] for s in spans] == ["A", "B"], "snapshot intervals")
    detached = set()
    for _, d1, h1, d2, h2 in spans:
        block = hours(datetime(2026, 12, int(d1), int(h1), tzinfo=UTC),
                      datetime(2026, 12, int(d2), int(h2), tzinfo=UTC))
        require(len(block) == 168, "snapshot duration")
        detached.update(block)
    tail = hours(cutoff, end)
    december = meta["disconnected_december"]
    require(len(detached) == 174
            and len(tail - detached) == december["missing_per_pair"] == 477
            and len(detached & kucoin) == december["paired_hours_per_pair"] == 171,
            "snapshot reconciliation")
    binance.update(detached)
    feeds = {"Binance": binance, "KuCoin": kucoin}
    counts = {k: Counter(t.date() for t in v) for k, v in feeds.items()}
    last = {k: max(v) for k, v in counts.items()}
    full = {k: {d for d, n in v.items() if n == 24} for k, v in counts.items()}
    paired = full["Binance"] & full["KuCoin"]
    floor = max(last.values()) + DAY
    eligible = sorted(d.isoformat() for d in paired if d >= floor)
    require(len(paired) == 501 and len({d for d in paired if d >= cutoff.date()}) == 7,
            "daily coverage")
    require(counts["Binance"][floor - DAY] == 3 and counts["KuCoin"][floor - DAY] == 0
            and floor.isoformat() == "2026-12-29" and not eligible, "exposure boundary")
    return {
        "scope": "Seven USDT spot pairs, 24 distinct completed hourly bars per UTC day per venue",
        "source_release_sha256": PIN,
        "feeds": {k: {
            "end_exclusive_utc": (max(v) + HOUR).strftime("%Y-%m-%dT%H:%MZ"),
            "last_exposed_day_utc": last[k].isoformat(),
            "last_exposed_day_hours": counts[k][last[k]],
            "last_complete_day_utc": max(full[k]).isoformat(),
        } for k, v in feeds.items()},
        "december_binance_gap_hours_per_pair_to_kucoin_end": len(tail - detached),
        "december_complete_paired_days": sum(d >= cutoff.date() for d in paired),
        "complete_paired_days_including_warmup_and_detached": len(paired),
        "first_whole_unseen_day_lower_bound_utc": floor.isoformat(),
        "unseen_eligible_observed_days": eligible,
        "unseen_eligible_observed_day_count": len(eligible),
    }


if __name__ == "__main__":
    print(json.dumps(check(), indent=2, sort_keys=True))
