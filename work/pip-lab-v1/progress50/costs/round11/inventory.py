"""Trace stored schedules to recorded accounts, without importing any strategy or preflight."""
from collections import defaultdict, Counter
import csv
from datetime import datetime, timedelta
from decimal import Decimal
from hashlib import file_digest, sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
FEES = {0, 200, 310, 3100}
LOW = {0, 200}
COINS = set("BNB BTC ETH SOL TAO XRP ZEC".split())
WEEK = "robustness/omit_jump"
ORIGINAL = {"original", "costs/impulse", WEEK}
LIMITS = COINS | {"TAO+ZEC"}


def receipt(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def rows(name, source, field="files"):
    path = ROOT / name
    pin = receipt(source)[field]
    with path.open("rb") as f:
        assert file_digest(f, "sha256").hexdigest() == (pin[path.name] if isinstance(pin, dict) else pin)
    with path.open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f, strict=True)


def static(period):
    start, end = {
        "early": (datetime(2024, 7, 8), datetime(2025, 7, 25)),
        "later": (datetime(2025, 8, 1), datetime(2026, 12, 28)),
    }[period]
    step = timedelta(hours=6)
    clock = [(start + i * step).strftime("%Y-%m-%dT%H:%MZ") for i in range((end - start) // step)]
    seq = defaultdict(list)
    def add(label, row, field="symbol"):
        symbol = row[field]
        assert symbol in COINS | {""}
        assert row["decision_utc"] == clock[len(seq[label])]
        seq[label].append(symbol)

    if period == "early":
        for row in rows("transfer/Nominations.csv", "transfer/Receipt.json"):
            if row["period"] == "early":
                add(row["rule"], row)
        assert set(seq) == ORIGINAL
        for row in rows("support/Earlier.csv", "support/Inputs.json", "predictions"):
            add("input:" + row["rule"], row)
        for name in ("original", WEEK):
            assert seq.pop("input:" + name) == seq[name]
        assert len([k for k in seq if k.startswith("input:ideas/")]) == 8
    else:
        for row in rows("Nominations.csv", "Nominated.json", "source"):
            add(row["rule"], row)
        assert len(seq) == 25 and ORIGINAL <= set(seq)
    for row in rows("support/Choices.csv", "support/Choices.json", "lists"):
        if row["period"] == period:
            for name in ("weekly", "confirmed", "plurality"):
                add(name, row, name)
    assert seq.pop("weekly") == seq[WEEK]
    for row in rows("support/Availability-choices.csv", "support/Availability-inputs.json"):
        if row["period"] == period:
            assert row["symbol"] not in row["omitted"].split("+")
            add("blocked:" + row["omitted"], row)
    assert {k.split(":")[1] for k in seq if k.startswith("blocked:")} == LIMITS
    assert all(len(s) == len(clock) and any(s) for s in seq.values())
    assert len(set(map(tuple, seq.values()))) == len(seq)
    digests = {k: sha256(",".join(v).encode("ascii")).hexdigest() for k, v in seq.items()}
    seen = set()
    for row in rows("support/Availability-schedules.csv", "support/Availability-inputs.json"):
        if row["period"] == period:
            name = "plurality" if row["omitted"] == "full" else "blocked:" + row["omitted"]
            assert name not in seen and digests[name] == row["sha256"]
            seen.add(name)
    assert len(seen) == 9
    return digests


def accounts(period):
    found = defaultdict(dict)
    dynamic = defaultdict(set)
    def register(name, row):
        fee = int(row["micro"])
        assert fee in FEES and fee not in found[name]
        assert int(row["missing"]) == int(row["unresolved"]) == 0
        assert Decimal(row["cash"]) == 8 + Decimal(row["total_net"])
        found[name][fee] = row
    def same_week(row):
        baseline = found[WEEK][int(row["micro"])]
        for key in ("cash", "sales", "no_best", "no_asset", "missing", "unresolved"):
            assert Decimal(baseline[key]) == Decimal(row[key])
    if period == "early":
        for row in rows("transfer/Accounts.csv", "transfer/Receipt.json"):
            if row["period"] == "early":
                register(row["rule"], row)
    else:
        for row in rows("Accounts.csv", "Screen.json", "accounts"):
            if row["span"] == "all":
                register(row["rule"], row)
    controls = Counter()
    for row in rows("support/Accounts.csv", "support/Receipt.json"):
        if row["period"] == period:
            if row["strategy"] == "weekly":
                same_week(row)
                controls["weekly", int(row["micro"])] += 1
            else:
                register(row["strategy"], row)
    for row in rows("support/Limited-accounts.csv", "support/Limited.json"):
        if row["period"] == period:
            register("blocked:" + row["omitted"], row)
    for row in rows("affordable/Accounts.csv", "affordable/Receipt.json"):
        if row["period"] == period:
            if row["strategy"] == "usual":
                same_week(row)
                controls["usual", int(row["micro"])] += 1
            else:
                dynamic[row["strategy"]].add(int(row["micro"]))
    assert controls == Counter((name, f) for name in ("weekly", "usual") for f in FEES)
    assert dynamic == {name: FEES for name in ("size", "rotate", "both")}
    return {k: set(d) for k, d in found.items()}


def reranked(period):
    prefix = ("early" if period == "early" else "full") + "|"
    fingerprints = {k: v for k, v in receipt("leaveout/Receipt.json")["assignments"].items()
                    if k.startswith(prefix)}
    ledger = Counter()
    for row in rows("leaveout/Accounts.csv", "leaveout/Receipt.json", "accounts"):
        key = "|".join(row[s] for s in ("period", "omitted", "rule"))
        if key.startswith(prefix):
            assert int(row["missing"]) == int(row["unresolved"]) == 0
            ledger[key, int(row["micro"])] += 1
    expected = {prefix + coin + "|" + rule for coin in COINS for rule in ORIGINAL}
    assert set(fingerprints) == expected and len(set(fingerprints.values())) == 21
    assert ledger == Counter((key, f) for key in expected for f in LOW)
    return fingerprints


def check_catalog(period, schedules, scores, hashes):
    """Optional read-only agreement test after the independent inventory has finished."""
    sys.path.insert(0, str(ROOT / "preflight"))
    import catalog
    db = catalog.build(period)
    manifest = db["registry"]
    assert len(manifest) == len(schedules) + len(hashes)
    assert len(db["picks"]) == len(schedules)
    checked = 0
    for name, fingerprint in schedules.items():
        key = name.removeprefix("input:")
        scope = "all"
        if key.startswith("blocked:"):
            key = scope = key.lower().replace(":", "/").replace("+", "_")
            file = "support/Limited-accounts.csv"
        elif key in ("plurality", "confirmed"):
            file = "support/Accounts.csv"
        else:
            file = "transfer/Accounts.csv" if period == "early" else "Accounts.csv"
        assert key in db["picks"]
        expected = {fee: file for fee in scores.get(name, set())}
        assert manifest[key] == dict(scope=scope, fingerprint=fingerprint, fees=expected)
        checked += len(expected)
    for name, fingerprint in hashes.items():
        _, coin, label = name.split("|")
        scope = "without/" + coin.lower()
        key = scope + "/" + label
        assert key not in db["picks"]
        assert manifest[key] == dict(scope=scope, fingerprint=fingerprint,
                                     fees={fee: "leaveout/Accounts.csv" for fee in LOW})
        checked += len(LOW)
    print(period, len(manifest), "schedule identities and", checked, "account links matched")


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2] == (3, 12)
    assert sys.argv[1:] in ([], ["--compare-catalog"])
    results = {}
    for period in ("early", "later"):
        schedules, scores, hashes = static(period), accounts(period), reranked(period)
        assert set(scores) <= set(schedules)
        assert not set(hashes.values()).intersection(schedules.values())
        for name in schedules:
            expected = set() if name.startswith("input:") else LOW if name.startswith("blocked:") else FEES
            assert scores.get(name, set()) == expected
        print(period, len(schedules), "distinct full lists")
        for f in sorted(FEES):
            scored = [name for name in schedules if f in scores.get(name, set())]
            print(f, len(scored), "scored,", len(schedules)-len(scored), "without a matching fee row")
        print("Only inputs:", sorted(set(schedules) - set(scores)))
        print(len(hashes), "separate digest-only scenarios at two charges each. Three dynamic labels excluded.")
        results[period] = (schedules, scores, hashes)
    if sys.argv[1:]:
        for period, inventory in results.items():
            check_catalog(period, *inventory)
