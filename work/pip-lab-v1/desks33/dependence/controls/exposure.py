"""Count reviews and first appearances separately within each closed projection.

Rows weight every review once. First weights each local asset once in scanner
order, across all amounts. A market is an (asset, pool) pair. Histogram keys
are appearance counts, values are numbers of assets at that count. Equal
timestamps can belong to distinct markets. Only chronology crosses windows.
One asset accounts for 14 of 56 impact reviews. Treating those reviews as
56 independent assets overstates breadth. A veto flag cannot name its source.
"""
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3] / "progress50/steps"
# Day in December 2026, UTC start, exclusive end, Rows.json and Plan.md hashes.
WINDOWS = {
    "sample": (29, "22:22", "22:29",
               "354b69a3f0d3db57eabf118116362720f24a5da8d5176b5633ed780b206ee7f2",
               "6dbead99aa0e0df5f9c16a7c7f7ac54eafaf6a28fa264e61bc4ee2e31d697135"),
    "diagnosis": (29, "22:32", "22:37",
                  "0869eaee92e8429bfbf28b3c32b4ec57aa177cd54e16dc0b86836725219a4528",
                  "fe196c85e61651edabfcd26d161bfdf08a3e59287ac00e3a16da7f3dd4ecbe6d"),
    "impact": (29, "22:42", "22:52",
               "815a4b5e9fa0ed60862216cc965f99b38c9c84da858949e1c50ac8e323f8a4c1",
               "c0613ef7dbe9455097eb8b8f4cafabf8967ba77dba9fcd289858ddc1e281ea8d"),
    "window": (29, "23:23", "23:53",
               "81d49f7f978b99bd64f951aad278a314aad99205b63a84b20fdb329cc15f91e5",
               "e0cd485d42c75b655bf72c30e2006ebbd6f2eded549a37590df4d537a835cd76"),
    "revisit": (30, "00:10", "00:25",
                "b465c5720742ca359f0f752733572bfed9c7ac6abd1c9d49c61c8f50b2fd894f",
                "1e83a754d0cb7b93008c0fd8a23ff1cac76dfbc8af3eda3a907051eabade7953"),
    "grouping": (30, "00:35", "00:45",
                 "feb8caee3973f0c3de8a39298deabbee574b8afd88e72ff12deb47aae0813b97",
                 "9310d443321db0f97a2f7b3445500954641e1edb1c730cdaf73b06e864e8fe88"),
    "amounts": (30, "01:00", "01:30",
                "ec8aaa1600c010c3cf888a6855e4b3c50193b5e047fc221514ddf50736ad599d",
                "36ee8c52c130ff35449d29bde8324f1666f9cfba2a2e072b730e53d2f1a3a084"),
}


def _require(ok):
    if not ok:
        raise ValueError("closed sample pin, chronology or denominator changed")


def _utc(seconds):
    whole = int(seconds)
    fraction = format(seconds-whole, "f")[1:].rstrip("0").rstrip(".")
    return datetime.fromtimestamp(whole, UTC).strftime("%Y-%m-%dT%H:%M:%S")+fraction+"Z"


def _votes(rows):
    counts = {}
    for role in ("rug", "macro", "veto"):
        _require(all(r[role] is None or type(r[role]) is bool for r in rows))
        counts[role] = sum(r[role] is True for r in rows)
    complete = [r for r in rows if r["rug"] is not None and r["macro"] is not None]
    missing = {k: sum(r[k] is None for r in rows) for k in counts}
    return dict(n=len(rows), **counts, both=sum(r["rug"] and r["macro"] for r in complete),
                pair_n=len(complete), missing=missing)


def proof():
    report = {}
    previous_end = previous_cycle = 0
    for sample, (day, start, finish, digest, protocol) in WINDOWS.items():
        folder = ROOT / sample
        raw, plan = (folder / "Rows.json").read_bytes(), (folder / "Plan.md").read_bytes()
        _require(sha256(raw).hexdigest() == digest and sha256(plan).hexdigest() == protocol)
        _require(all(x.encode() in plan for x in (start, finish, f"{day} December 2026")))
        lo, hi = [int(datetime.fromisoformat(f"2026-12-{day}T{hm}:00Z").timestamp())
                  for hm in (start, finish)]
        _require(previous_end <= lo < hi)
        rows = json.loads(raw, parse_float=Decimal)
        _require(type(rows) is list and bool(rows))
        first, owners, labels, seen = {}, {}, set(), set()
        assets, markets, cycles = Counter(), Counter(), Counter()
        times = []
        for i, row in enumerate(rows):
            _require(type(row["i"]) is int and row["i"] == i)
            c, a, p, at = (row[k] for k in ("cycle", "asset", "pool", "at"))
            _require(all(type(v) is int and v > 0 for v in (c, a, p)))
            _require(type(at) in (Decimal, int) and lo <= at < hi)
            _require(c > previous_cycle and (not i or 0 <= c-rows[i-1]["cycle"] <= 1))
            _require((c, a) not in seen and a != p and a not in owners and p not in first)
            seen.add((c, a))
            for label in (a, p):
                _require(label in labels or label == len(labels)+1)
                labels.add(label)
            _require(owners.setdefault(p, a) == a)
            times.append(Decimal(at))
            first.setdefault(a, row)
            cycles[c] += 1
            assets[a] += 1
            markets[a, p] += 1
        gaps = [b-a for a, b in zip(times, times[1:])]
        _require(0 <= min(gaps) <= max(gaps) <= 120 and times[0]-lo <= 90 and hi-times[-1] <= 90)
        _require(max(cycles.values()) <= 3 and len(cycles) == max(cycles)-min(cycles)+1)
        weights = Counter(assets.values())
        _require(sum(k*v for k, v in weights.items()) == len(rows) and weights.total() == len(first))
        report[sample] = dict(
            rows=len(rows), assets=len(first), markets=len(markets), pools=len(owners),
            cycles=len(cycles), first_cycle=min(cycles), last_cycle=max(cycles),
            start_utc=_utc(lo), end_exclusive_utc=_utc(hi), first_utc=_utc(times[0]), last_utc=_utc(times[-1]),
            edge_seconds=[str(times[0]-lo), str(hi-times[-1])], largest_gap_seconds=str(max(gaps)),
            tied_timestamps=gaps.count(0), repeats=len(rows)-len(first), market_repeats=len(rows)-len(markets),
            weights={str(k): weights[k] for k in sorted(weights)}, max_share=[max(weights), len(rows)],
            all=_votes(rows), first=_votes(list(first.values())))
        previous_end, previous_cycle = hi, max(cycles)
    return report
