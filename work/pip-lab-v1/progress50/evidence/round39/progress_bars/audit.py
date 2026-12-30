"""PIP-367. Account-level audit of the published six-hour exit comparison only."""
import csv
from datetime import date
from decimal import Decimal as D, localcontext
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path


_ROOT = Path(__file__).resolve().parents[3]
_PREFIX = "ideas/round35/"
SOURCES = {
    _PREFIX+"Accounts.csv": "e841b7f75f29a25753185d97f92c326c835d2bfc44de5439dd6a64da94c99b20",
    _PREFIX+"Agreement.json": "e5577d6b2cec657d6e68a120893e173d52da9f8692044e4a18317848bef96b4e",
    _PREFIX+"Plan.md": "db41eb07bb98961b8c495f9df7e834b2f15f871f6d47cdd0a67b79103bdea164",
    _PREFIX+"Release.json": "37313d68258fd209ef537814fdf479a65a0ec4a4e10a313b32be1361ac52a623",
    _PREFIX+"Review.md": "711ccbf2b1f188ba8c2bd8c38025af9fd377af8fda0c875974b881a29e406c7c",
}
_DAYS = {window: (date(2026, 12, 1) - date(year, 8, 1)).days
         for window, year in (("full", 2025), ("restart", 2026))}
_KEYS = set(product(_DAYS, ("kucoin", "binance"), ("0", "200")))
_START = D("8")


def _need(ok, reason):
    if not ok:
        raise ValueError(reason)


def _read(name):
    key = _PREFIX + name
    path = _ROOT / key
    _need(path.resolve() == path and path.is_file() and path.stat().st_size <= 65536,
          "Unavailable historical input")
    raw = path.read_bytes()
    _need(sha256(raw).hexdigest() == SOURCES[key], "Changed historical input " + name)
    return raw.decode("utf-8")


def _metadata(plan, review, release, agreement):
    files = release["files"]
    for path, digest in SOURCES.items():
        if not path.endswith("Release.json"):
            _need(files[path.removeprefix(_PREFIX)] == digest, "Release seal mismatch")
    _need(release["agreement"] == files["Agreement.json"] and
          agreement["files"]["Accounts.csv"] == files["Accounts.csv"] == files["retest/Accounts.csv"]
          and agreement["critic"]["Accounts.csv"] == files["critic/Accounts.csv"]
          and files["critic/Accounts.csv"] != files["Accounts.csv"], "Account pin mismatch")
    for field, path in (("freeze", "Freeze.json"), ("primary", "retest/Receipt.json"),
                        ("critic_freeze", "critic/Frozen.json"), ("critic_receipt", "critic/Receipt.json"),
                        ("program", "reconcile.py")):
        _need(agreement[field] == files[path], "Review pin mismatch " + field)
    _need(release["verified"] == agreement["verified"] and release["cases"] ==
          agreement["verified"]["Accounts"] == 8 and release["historical"] is True
          and release["overlapping"] is True and release["passed"] is agreement["passed"] is False
          and release["accepted_for_live_use"] is agreement["accepted_for_live_use"] is False,
          "Incorrect account scope")
    _need("both 00:00 UTC August 1 starts" in plan and
          "The first begins in 2025 and covers 487 days. Restart begins in 2026 and covers 122 days."
          in plan and "Both end before December 1, 2026 UTC." in plan and
          "Both windows end November 30, 2026 inclusive UTC." in review and
          "Full begins August 1, 2025" in review and "Restart begins August 1, 2026" in review
          and (release["original_days"], release["restart_days"]) == (_DAYS["full"], _DAYS["restart"]),
          "Date boundary mismatch")


def _flags(cash, passive, control, no_best, no_asset, sales, micro):
    return dict(cash=cash > _START, passive=cash > passive, control=cash > control,
                no_best=no_best > _START, no_asset=no_asset > _START, sales=sales >= 100,
                extra=micro == "200" and cash > _START)


def _case(row, independent):
    window, fee = row["window"], row["micro"]
    _need(row["missing"] == row["unresolved"] == "0" and not row["problem"]
          and D(row["outstanding_debit"]) == 0, "Incomplete case")
    sales = int(row["sales"])
    _need(independent["days"] == _DAYS[window] and independent["hours"] == 24 * _DAYS[window]
          and sum(independent["counts"].values()) == 4 * _DAYS[window]
          and independent["counts"]["bought"] == sales == sum(independent["exits"].values()),
          "Date or sale count mismatch")
    cash, passive, control, no_best, no_asset = (
        D(row[field]) for field in ("cash", "passive", "control", "no_best", "no_asset"))
    by_coin = {k: D(v) for k, v in independent["net_by_symbol"].items()}
    _need(cash == D(row["remaining_cash"]) == _START + D(row["gross"]) - D(row["cost"])
          == _START + sum(by_coin.values()) and cash - control == D(independent["delta"]),
          "Net proceeds mismatch")
    best = max(D(0), *by_coin.values())
    top = min(k for k, v in by_coin.items() if v == best) if best > 0 else ""
    _need(row["top"] == top and no_asset == cash - best and no_best <= cash,
          "Removal mismatch")
    flags = _flags(cash, passive, control, no_best, no_asset, sales, fee)
    expected = dict(above_cash=flags["cash"], above_daily=flags["control"],
                    above_passive=flags["passive"])
    if window == "full":
        expected.update({key: flags[key] for key in ("sales", "no_best", "no_asset")})
    _need(set(independent["tests"]) == set(expected)
          and all(independent["tests"][k] is v for k, v in expected.items()),
          "Independent test mismatch")
    return flags


def _counts(rows, agreement):
    results = {}
    comparisons = agreement["comparisons"]
    _need(set(comparisons) == {"|".join(k) for k in _KEYS}, "Missing independent comparison")
    for row in rows:
        key = (row["window"], row["feed"], row["micro"])
        _need(key in _KEYS and key not in results, "Unexpected or duplicate case")
        results[key] = _case(row, comparisons["|".join(key)])
    _need(set(results) == _KEYS, "Missing case")
    _need(sum(v["counts"]["bought"] for v in comparisons.values()) ==
          agreement["verified"]["Sales"], "Unreconciled sales count")
    return {window: {field: sum(v[field] for key, v in results.items() if key[0] == window)
                     for field in next(iter(results.values()))} for window in _DAYS}


def proof():
    agreement = json.loads(_read("Agreement.json"))
    _metadata(_read("Plan.md"), _read("Review.md"), json.loads(_read("Release.json")), agreement)
    with localcontext() as ctx:
        ctx.prec = 50
        rows = csv.DictReader(StringIO(_read("Accounts.csv")), strict=True)
        totals = _counts(rows, agreement)
    return dict(round=35, **totals, review=(
        "Eight accounts match the sealed agreement. The 487-day and 122-day windows start "
        "August 1, 2025 and August 1, 2026 and end before December 1, 2026 UTC. No full "
        "case beat daily or survived removing ZEC. The overlapping restart lost in all "
        "four cases. Its sales and removal checks are additional diagnostics. This checks "
        "reported balances and review fingerprints without replaying trades."))
