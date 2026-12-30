"""Audit only the eight released round 25 summaries and their recorded agreement."""
import csv
from datetime import date
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path


BASE = Path(__file__).resolve().parents[3]
PREFIX = "ideas/round25/"
SOURCES = {
    PREFIX + "Accounts.csv": "3138847117b2c0884c161f7ea4f75a41b44797e9d19db65cc09adff1748d0494",
    PREFIX + "Agreement.json": "06ca4157ecc44a62128aa8cf62d98a08e1d184b574912ffc4508d822916261f9",
    PREFIX + "Plan.md": "7027ae8cd9cdec1c8c1cd4434449473190423bcfcbbab574ae97430f125fb1ca",
    PREFIX + "Release.json": "da377de3f68d1d13aa03a43f44ed0e0b032cde79aa44936bd9453e4bfc09ee5c",
    PREFIX + "Review.md": "3f31a8f3f5420e15c134f56c643bc113c08e987f6d719dd58acf577ba94ba3e4",
}
STARTS = {"full": date(2025, 8, 1), "restart": date(2026, 8, 1)}
END = date(2026, 12, 1)
HOURS = {k: (END - d).days * 24 for k, d in STARTS.items()}
CASES = set(product(STARTS, ("kucoin", "binance"), ("0", "200")))
KEY = ("window", "feed", "micro")
FIELDS = ("cash", "passive", "control", "no_best", "no_asset", "sales", "extra")


def _check(ok, message):
    if not ok:
        raise ValueError(message)


def _load(blobs):
    for name, pin in SOURCES.items():
        _check(name in blobs and sha256(blobs[name]).hexdigest() == pin, "changed input " + name)
    return (list(csv.DictReader(StringIO(blobs[PREFIX+"Accounts.csv"].decode(), newline=""), strict=True)),
            json.loads(blobs[PREFIX+"Agreement.json"]), json.loads(blobs[PREFIX+"Release.json"]),
            blobs[PREFIX+"Plan.md"].decode(), blobs[PREFIX+"Review.md"].decode())


def _metadata(agreement, release, plan, review):
    files = release["files"]
    for name in ("Accounts.csv", "Agreement.json", "Plan.md", "Review.md"):
        _check(files[name] == SOURCES[PREFIX+name], "release pin mismatch " + name)
    # Compare the two signed-off lists of fingerprints. Never open the underlying ledgers.
    for name in ("Accounts.csv", "Sales.csv", "Reviews.csv"):
        _check(agreement["files"][name] == files[name] == files["retest/"+name], "primary pin mismatch")
        _check(agreement["critic"][name] == files["critic/"+name], "critic pin mismatch")
    for key, name in (("primary", "retest/Receipt.json"), ("critic_freeze", "critic/Frozen.json"),
                      ("controls", "recovery/Controls.csv"), ("freeze", "Freeze.json"), ("program", "check.py")):
        _check(agreement[key] == files[name], "agreement reference mismatch " + key)
    _check(release["calendar_overlap"] is True and release["historical"] is True
           and release["differences_reconciled"] is True and release["key"] == list(KEY)
           and release["cases"] == len(CASES)
           and agreement["new_quote_pairs"] == release["new_quote_pairs"] == 0
           and agreement["accepted_for_live_use"] is False, "scope mismatch")
    _check("August 1, 2025 through November 30, 2026 UTC" in plan
           and "restart begins August 1, 2026" in plan and "December 1, 2026 exclusive" in plan,
           "unexpected planned calendar")
    _check("August 1, 2025 through November 30, 2026 UTC" in review
           and "August 1, 2026 restart" in review, "review dates differ")
    for window, hours in HOURS.items():
        _check(release[window+"_hours"] == hours and f"{hours//24} days or {hours:,} hours" in review,
               "duration mismatch")


def _amount(text):
    try:
        value = Decimal(text)
    except (TypeError, InvalidOperation):
        raise ValueError("missing or invalid amount") from None
    _check(value.is_finite(), "nonfinite amount")
    return value


def _flags(row):
    cash = _amount(row["cash"])
    return dict(cash=cash > 8, passive=cash > _amount(row["passive"]),
                control=cash > _amount(row["control"]), no_best=_amount(row["no_best"]) > 8,
                no_asset=_amount(row["no_asset"]) > 8, sales=int(row["sales"]) >= 100,
                extra=row["micro"] == "200" and cash > 8)


def _audit(rows, agreement, release, plan, review):
    _metadata(agreement, release, plan, review)
    comparisons = agreement["comparisons"]
    _check(set(comparisons) == {"|".join(k) for k in CASES}, "missing agreement case")
    seen = set()
    totals = {w: dict.fromkeys(FIELDS, 0) for w in STARTS}
    sales = reviews = common = 0
    passed = True
    for row in rows:
        k = tuple(row[key] for key in KEY)
        _check(k in CASES and k not in seen, "duplicate or unknown case")
        seen.add(k)
        window = k[0]
        record = comparisons["|".join(k)]
        counts = record["counts"]
        _check(row["missing"] == row["unresolved"] == "0" and not row["problem"]
               and _amount(row["outstanding_debit"]) == 0
               and _amount(row["cash"]) == _amount(row["remaining_cash"]), "incomplete account")
        _check(counts["bought"] == int(row["sales"]) and sum(counts.values()) * 6 == HOURS[window]
               and counts["budget"] == int(row["budget"])
               and counts.get("close", 0) == int(row["refused_close"])
               and counts.get("open", 0) == int(row["refused_open"]), "review count mismatch")
        sales += counts["bought"]
        reviews += sum(counts.values())
        common += record["common_daily_lots"]
        flags = _flags(row)
        required = dict(above_cash=flags["cash"], above_daily=flags["control"], above_passive=flags["passive"])
        if window == "full":
            required.update({name: flags[name] for name in ("no_best", "no_asset", "sales")})
        _check(required == record["tests"], "comparison differs from the recorded agreement")
        passed = passed and all(required.values())
        for name, value in flags.items():
            totals[window][name] += int(value)
    _check(seen == CASES and agreement["verified"] == dict(Accounts=len(rows), Reviews=reviews, Sales=sales)
           and release["matched_original_lots"] == common, "incomplete review totals")
    _check(agreement["passed"] is passed and release["passed"] is passed, "published decision mismatch")
    return dict(round=25, **totals, review=(
        "The weekly cap failed. The release and independent agreement cover eight historical accounts "
        "on overlapping dates. Restart removals and the 100-sale count are diagnostics. "
        "This checks the summaries and recorded fingerprints only. No new quotes were collected."))


def proof():
    return _audit(*_load({name: (BASE/name).read_bytes() for name in SOURCES}))


if __name__ == "__main__":
    print(json.dumps(proof(), indent=2))
