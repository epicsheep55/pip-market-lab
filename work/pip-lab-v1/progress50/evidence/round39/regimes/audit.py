"""Recount the eight released Round 31 accounts. No price or sales-ledger access."""
import csv
from datetime import date
from decimal import Decimal as D, localcontext
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path


_ROOT = Path(__file__).resolve().parents[3]
_DIR = "ideas/round31/"
SOURCES = {
    _DIR + "Accounts.csv": "49a71b6b1f2921d76a078c023802d0a5de619a5b9188da02ee719db767835765",
    _DIR + "Agreement.json": "e63a4682ce34b9d833bced1189816d45ab240040754350e3887d680069588a0b",
    _DIR + "Plan.md": "2e94042079d88e30b465b362bd9241fdaf4f9f91bff15e10e6bc14633bfa1c4e",
    _DIR + "Release.json": "e06d66d14262b897021753085f917d180bb00085bdbd99063f5194de6ae4a95e",
    _DIR + "Review.md": "f2959a1b4d7a907e7b5109cec3545e12a9eaf5fc98d93e5e7d260304c902f954",
}
_END = date(2026, 12, 1)
_DAYS = {key: (_END - date(year, 8, 1)).days
         for key, year in (("full", 2025), ("restart", 2026))}
_CASES = {f"{window}|{feed}|{micro}" for window in _DAYS
          for feed in ("kucoin", "binance") for micro in ("0", "200")}


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _records():
    raw = {}
    for name, pin in SOURCES.items():
        path = _ROOT / name
        _require(path == path.resolve() and path.is_relative_to(_ROOT), "Unexpected path")
        data = path.read_bytes()
        _require(sha256(data).hexdigest() == pin, "Changed reviewed record " + name)
        raw[path.name] = data
    return raw


def _verify(raw):
    release = json.loads(raw["Release.json"])
    agreement = json.loads(raw["Agreement.json"])
    pins = release["files"]
    for name in ("Accounts.csv", "Agreement.json", "Plan.md", "Review.md"):
        _require(pins[name] == sha256(raw[name]).hexdigest(), "Release mismatch " + name)
    _require(release["agreement"] == pins["Agreement.json"]
             and agreement["files"]["Accounts.csv"] == pins["Accounts.csv"],
             "Account not bound to the released review")
    # Compare recorded fingerprints only. No critic ledger or receipt is opened.
    for name, value in agreement["critic"].items():
        _require(pins["critic/" + name] == value, "Independent evidence pin mismatch")
    _require(agreement["critic"]["Accounts.csv"] != pins["Accounts.csv"]
             and agreement["critic_receipt"] == pins["critic/Receipt.json"]
             and agreement["critic_freeze"] == pins["critic/Arithmetic.json"]
             and agreement["schedule"] == release["schedule"] == pins["critic/Schedule.csv"]
             and agreement["primary"] == pins["retest/Receipt.json"]
             and agreement["freeze"] == pins["Freeze.json"], "Unmatched independent review")
    _require(release["verified"] == agreement["verified"]
             and release["cases"] == agreement["verified"]["Accounts"] == 8
             and release["key"] == ["window", "feed", "micro"]
             and agreement["comparisons"].keys() == _CASES, "Wrong review coverage")
    _require(release["historical"] is release["overlapping"] is True
             and release["accepted_for_live_use"] is agreement["accepted_for_live_use"] is False
             and release["passed"] is agreement["passed"] is False
             and release["new_quote_pairs"] == agreement["new_quote_pairs"] == 0
             and agreement["proven_timely_receipts"] == 0, "Historical rejection changed")
    plan = raw["Plan.md"].decode("utf-8")
    review = raw["Review.md"].decode("utf-8")
    _require("August 1, 2025 00:00 UTC for 487 days" in plan
             and "August 1, 2026 00:00 UTC for 122 days" in plan
             and "End both before December 1, 2026" in plan
             and "Both windows end November 30, 2026 inclusive UTC" in review
             and "Full begins August 1, 2025" in review and "Restart begins August 1, 2026" in review
             and release["original_days"] == _DAYS["full"]
             and release["restart_days"] == _DAYS["restart"], "Calendar mismatch")
    return agreement


def _criteria(row):
    cash = D(row["cash"])
    return dict(cash=cash > 8, passive=cash > D(row["passive"]),
                control=cash > D(row["control"]), no_best=D(row["no_best"]) > 8,
                no_asset=D(row["no_asset"]) > 8, sales=int(row["sales"]) >= 100,
                extra=row["micro"] == "200" and cash > 8)


def _count(raw, agreement):
    totals = {window: dict.fromkeys(("cash", "passive", "control", "no_best",
                                     "no_asset", "sales", "extra"), 0) for window in _DAYS}
    seen = set()
    sales = 0
    for row in csv.DictReader(StringIO(raw["Accounts.csv"].decode("ascii")), strict=True):
        key = "|".join(row[k] for k in ("window", "feed", "micro"))
        _require(key in _CASES and key not in seen, "Missing or duplicated case")
        seen.add(key)
        window = row["window"]
        matched = agreement["comparisons"][key]
        _require(matched["days"] == _DAYS[window] and matched["hours"] == 24 * _DAYS[window]
                 and matched["counts"]["bought"] == int(row["sales"]), "Exposure mismatch")
        _require(not row["problem"] and row["missing"] == row["unresolved"] == "0"
                 and D(row["outstanding_debit"]) == 0, "Unresolved account")
        cash = D(row["cash"])
        contributions = list(map(D, matched["net_by_symbol"].values()))
        _require(cash == D(row["remaining_cash"]) == 8 + D(row["gross"]) - D(row["cost"])
                 == 8 + sum(contributions) and cash - D(row["control"]) == D(matched["delta"])
                 and cash - max(D(0), *contributions) == D(row["no_asset"]),
                 "Net, control or removal discrepancy")
        if window == "full":
            _require(row["top"] == "ZEC" and D(row["no_zec"]) == D(row["no_asset"])
                     and D(matched["net_by_symbol"]["ZEC"]) == max(contributions),
                     "Leading coin no longer matches review")
        checks = _criteria(row)
        recorded = dict(above_cash=checks["cash"], above_passive=checks["passive"],
                        above_daily=checks["control"])
        if window == "full":
            recorded.update({k: checks[k] for k in ("no_best", "no_asset", "sales")})
        _require(matched["tests"] == recorded, "Independent test mismatch")
        for field, passed in checks.items():
            totals[window][field] += int(passed)
        sales += int(row["sales"])
    _require(seen == _CASES and sales == agreement["verified"]["Sales"], "Incomplete case set")
    return totals


def proof():
    raw = _records()
    agreement = _verify(raw)
    with localcontext() as context:
        context.prec = 50
        counts = _count(raw, agreement)
    return dict(round=31, **counts, review=(
        "Rejected. All four full cases trailed daily and fell below $8 without ZEC. "
        "Every restart trailed cash and passive SOL. Both end 30 November 2026 UTC. "
        "The 122-day restart overlaps the 487-day history. Restart removal and sales "
        "counts are diagnostics. Review fingerprints matched. No new prices or fills were verified."))
