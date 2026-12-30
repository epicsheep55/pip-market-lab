"""Independent PIP-444 calendar proof and synthetic integration regression."""
from collections import Counter
from datetime import datetime, timedelta, UTC
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[3]
SNAP = "progress50/ideas/breadth/round2/Note.md"
PAGES = "teams/venue_archive_check/Verified-20261228T231500Z.json"
PLAN = "progress50/ideas/round15/Plan.md"
PINS = {
    SNAP: "f353ca83d9c0f60d0267cc09f72f9adbd80bea0112b0d0c9f2e9614930c47871",
    PAGES: "a02c35e8359bbb53c2edc644edfd855bceef12fb49212288a8dae71ca5da39cd",
    PLAN: "f0fa96894fdf85215121527105d9cb5d49ac87e4e36a1644a2aadd929c1cd73a",
}
HOUR = timedelta(hours=1)
DAY = 24 * HOUR
START = datetime(2026, 12, 1, tzinfo=UTC)
SYMBOLS = set("BNB BTC ETH SOL TAO XRP ZEC".split())


def require(ok, why):
    if not ok:
        raise ValueError(why)


def read(name):
    raw = (ROOT / name).read_bytes()
    require(sha256(raw).hexdigest() == PINS[name], name)
    return raw.decode("utf-8")


def hours(lo, hi):
    require(lo < hi and not ((hi - lo) % HOUR), "bad hour span")
    return {lo + i * HOUR for i in range((hi - lo) // HOUR)}


def ceil_day(t):
    start = t.replace(hour=0, minute=0, second=0, microsecond=0)
    return start if t == start else start + DAY


def regression():
    here = Path(__file__).resolve().parent
    receipt = (here / "First.json").read_bytes()
    require(sha256(receipt).hexdigest() ==
            "2cb3f7f0c8fa7135b9302522e5a418166f4dd883c5c0c2162de2b546b9b7f3e0",
            "original counterexample receipt")
    first = json.loads(receipt)
    for file, digest in first["pins"].items():
        require(sha256((here / file).read_bytes()).hexdigest() == digest, file)
    spec = importlib.util.spec_from_file_location("critic_probes", here / "probes.py")
    probes = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probes)
    now = probes.check()
    expected = dict(first["observed"], rejected_batch_ancestor="lineage")
    require(now == expected, "integration regression")
    return now


def check():
    # Reconstruct per-symbol continuity from a separate venue reviewer's page ledger.
    archive = json.loads(read(PAGES))
    require(archive["complete_coverage"] is True and len(archive["ledger"]) == 63,
            "incomplete KuCoin archive")
    ends = set()
    for symbol in sorted(SYMBOLS):
        pages = {p["file"]: p for p in archive["ledger"] if p["file"].startswith(symbol + "-")}
        require(len(pages) == 9, symbol)
        cursor = int(datetime(2025, 7, 25, tzinfo=UTC).timestamp())
        for i in range(9):
            p = pages[f"{symbol}-{i}.json"]
            require(p["raw_match"] is True and p["missing"] == 0 and
                    p["page_hours"] == p["admitted"] == p["response_rows"] > 0 and
                    cursor == p["start"] and
                    p["stop_exclusive"] == cursor + p["admitted"] * 3600, p["file"])
            cursor = p["stop_exclusive"]
        ends.add(datetime.fromtimestamp(cursor, UTC))
    require(ends == {START + 27 * DAY}, "KuCoin endpoint")
    k_end = ends.pop()
    kucoin = hours(START, k_end)
    require("both ending December 28, 2026 exclusive" in read(PLAN), "prior KuCoin scope")

    # Only the verified summary is in scope. Never open the two underlying snapshots.
    note = read(SNAP)
    spans = re.findall(r"covers (\d+) Dec (\d+):00 through (\d+) Dec (\d+):00", note)
    require(len(spans) == 2 and "ends excluded" in note and
            "BNB, BTC, ETH, SOL, TAO, XRP and ZEC" in note, "snapshot bounds")
    a, b = [hours(START.replace(day=int(d), hour=int(h)),
                  START.replace(day=int(e), hour=int(j))) for d, h, e, j in spans]
    require((len(a), len(b), len(a & b)) == (168, 168, 162), "snapshot duplication")
    binance = a | b
    exposed = kucoin | binance
    paired = kucoin & binance
    deadline = max(exposed) + HOUR
    floor = ceil_day(deadline)
    require(deadline == k_end + 3 * HOUR and ceil_day(k_end) == k_end and
            floor == START + 28 * DAY, "day ceiling")
    require(kucoin - binance == hours(START, min(binance)), "location of Binance gap")
    require((len(kucoin - binance), len(paired), len(binance - kucoin)) == (477, 171, 3),
            "December partition")

    # Counts per UTC day are [KuCoin only, both, Binance only, undocumented].
    buckets = Counter()
    for n in range((floor - START) // DAY):
        lo = START + n * DAY
        day = hours(lo, lo + DAY)
        buckets[(len(day & (kucoin - binance)), len(day & paired),
                 len(day & (binance - kucoin)), len(day - exposed))] += 1
    require(buckets == {(24, 0, 0, 0): 19, (21, 3, 0, 0): 1,
                        (0, 24, 0, 0): 7, (0, 0, 3, 21): 1}, "daily masks")

    # Two hypothetical histories agree on all named inputs but disagree on prior access.
    # A single unrecorded external read spoils one of 24 hours without changing the files.
    next_day = hours(floor, floor + DAY)
    hidden_read = floor + 23 * HOUR
    worlds = (exposed, exposed | {hidden_read})
    require(all(w & exposed == exposed for w in worlds) and
            [len(next_day - w) for w in worlds] == [24, 23], "absence of proof")
    return {
        "metadata_sha256": PINS.copy(),
        "kucoin_verified_pages": 63,
        "kucoin_end_exclusive_utc": k_end.isoformat(),
        "latest_named_bar_end_exclusive_utc": deadline.isoformat(),
        "first_whole_day_outside_named_bars_utc": floor.date().isoformat(),
        "december_hours_per_symbol_through_28": {
            "kucoin_only": len(kucoin - binance), "paired": len(paired),
            "binance_only": len(binance - kucoin), "undocumented": len(hours(START, floor) - exposed),
        },
        "days_touching_prior_bars": sum(buckets.values()),
        "days_with_24_paired_hours": buckets[(0, 24, 0, 0)],
        "hypothetical_unseen_hours_on_29": [len(next_day - w) for w in worlds],
        "certified_unseen_days": 0,
        "synthetic_integration": regression(),
    }


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True, indent=2))
