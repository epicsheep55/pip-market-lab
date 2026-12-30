"""PIP-468. Compare exact field requirements with wider archival requests."""

import csv
import hashlib
import io
import json
import runpy
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PIN = "f194086a83480e943a079bb411b6e233962528cc6c8618a206c40de0d74fa53c"
ALL = frozenset(("open", "low", "close"))
NEED = {"reference": {"close"}, "interim": ALL, "expiry": {"open"}}
STEP = timedelta(hours=1)
CUTOFF = datetime(2026, 12, 1, tzinfo=timezone.utc)


def require(test, detail):
    if not test:
        raise ValueError(detail)


def roles(nominations):
    """Keep three timestamp sets separate until union, even on a reused hour."""
    groups = {name: set() for name in NEED}
    for symbol, decision, hours in nominations:
        expiry = decision + (hours + 1) * STEP
        if expiry >= CUTOFF:
            continue
        groups["reference"].add((symbol, int((decision - STEP).timestamp())))
        groups["expiry"].add((symbol, int(expiry.timestamp())))
        cursor = expiry - STEP
        while cursor > decision:
            groups["interim"].add((symbol, int(cursor.timestamp())))
            cursor -= STEP
    return groups


def fields(groups, wide=False):
    combined = {}
    for name, keys in groups.items():
        required = ALL if wide and name == "expiry" else NEED[name]
        for key in keys:
            combined.setdefault(key, set()).update(required)
    return combined


def tally(grid):
    by_field = Counter(field for required in grid.values() for field in required)
    return {"keys": len(grid), "fields": by_field.total(), "by_field": dict(sorted(by_field.items()))}


def census(groups, preferred):
    minimum = fields(groups)
    require(fields(groups, wide=True) == preferred, "preferred field membership mismatch")
    require(minimum.keys() == preferred.keys(), "missing or stray key")
    masks = Counter()
    for key, required in minimum.items():
        names = [name for name, values in groups.items() if key in values]
        masks["+".join(names)] += 1
        require(required <= preferred[key], "required fields omitted")
    separate = {name: {"keys": len(keys), "fields": len(keys) * len(NEED[name])}
                for name, keys in groups.items()}
    small, larger = tally(minimum), tally(preferred)
    whole = 3 * len(minimum)
    require(whole - small["fields"] == 2 * (masks["reference"] + masks["expiry"])
            + masks["reference+expiry"], "field surplus differs from role membership")
    return {"roles": separate, "role_combinations": dict(sorted(masks.items())),
            "minimum": small, "preferred": larger,
            "all_three_fields": whole,
            "extra_preferred_fields": larger["fields"] - small["fields"],
            "extra_all_three_fields": whole - small["fields"],
            "repeated_fields_across_roles": sum(s["fields"] for s in separate.values()) - small["fields"]}


def deletion_examples():
    """Synthetic presence flags only. True means this deletion breaks coverage."""
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    one = [("X", base, 24)]
    pairs = one + [("X", base + 6 * STEP, 24)]
    probes = {}
    for label, calls, offset, field, expected in [
        ("prior_close", one, -1, "close", (True, True, True)),
        ("interim_close", one, 12, "close", (True, True, True)),
        ("expiry_open", one, 25, "open", (True, True, True)),
        ("expiry_low", one, 25, "low", (False, True, True)),
        ("expiry_close", one, 25, "close", (False, True, True)),
        ("prior_open", one, -1, "open", (False, False, True)),
        ("expiry_low_also_interim", pairs, 25, "low", (True, True, True)),
        ("expiry_close_also_interim", pairs, 25, "close", (True, True, True)),
    ]:
        groups = roles(calls)
        minimal, preferred = fields(groups), fields(groups, wide=True)
        whole = {key: ALL for key in minimal}
        available = {key: set(ALL) for key in minimal}
        available["X", int((base + offset * STEP).timestamp())].remove(field)
        missing = tuple(any(req - available[k] for k, req in test.items())
                        for test in (minimal, preferred, whole))
        require(missing == expected, label)
        probes[label] = dict(zip(("minimum", "preferred", "all_three"), missing, strict=True))
    return probes


def check():
    path = ROOT / "relay128/ideas/breadth/Schedule.csv"
    with path.open("rb") as f:
        raw = f.read(121342)
    require(hashlib.sha256(raw).hexdigest() == PIN, "nomination source changed")
    records = []
    for row in csv.DictReader(io.StringIO(raw.decode("ascii")), strict=True):
        if row["symbol"]:
            t = datetime.strptime(row["decision"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
            records.append((row["feed"], row["symbol"], t, int(row["hours"])))
    preferred = runpy.run_path(str(Path(__file__).with_name("check.py")))["demand"]()
    cases = {}
    for signal in ("kucoin", "binance"):
        for window, year in (("full", 2025), ("restart", 2026)):
            start = datetime(year, 8, 1, tzinfo=timezone.utc)
            calls = ((s, t, h) for feed, s, t, h in records if feed == signal and t >= start)
            cases[signal + "|" + window] = census(roles(calls), preferred[signal, window])
    return {"cases": cases, "missing_after_deletion": deletion_examples()}


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
