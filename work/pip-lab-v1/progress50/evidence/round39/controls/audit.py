"""Round 27 only. Recount the sealed settlement comparisons without opening ledgers."""
import csv
import io
import json
from datetime import date
from decimal import Decimal, localcontext
from hashlib import sha256
from itertools import product
from pathlib import Path


SOURCES = {
    "ideas/round27/Plan.md": "69bad9eae77526ef266ded0c32037eb6dea4811a880639b85babae975c0770ad",
    "ideas/round27/Accounts.csv": "7cafb61e64e98dcaec7a4e3071d8c88c11c8766149f4c6de1af98e48bca6ed87",
    "ideas/round27/Agreement.json": "c8e21b3714da34eccfcc7e5788d2e81622e9d60bfa4c807c17596834bdff6dba",
    "ideas/round27/Release.json": "4dae1f42bc6f1bf52d2aac6e2b3e6a1dcdca05a9e3c0ef607e1ef166939300a7",
    "ideas/round27/Review.md": "85488bf926bcc985b82ff1790d5d96704c1632687b6a76b878dfe8f6ea33b80a",
}
_DAYS = {key: (date(2026, 12, 1) - date(year, 8, 1)).days
         for key, year in (("full", 2025), ("restart", 2026))}
_FIELDS = {"cash": "above_cash", "passive": "above_passive", "control": "above_daily",
           "no_best": "no_best", "no_asset": "no_asset", "sales": "sales"}


def _require(ok, why):
    if not ok:
        raise ValueError(why)


def _read():
    data = {}
    root = Path(__file__).resolve().parents[3]
    for name, pin in SOURCES.items():
        raw = (root / name).read_bytes()
        _require(sha256(raw).hexdigest() == pin, "Unsealed source " + name)
        data[Path(name).name] = raw.decode("utf-8")
    return data


def _check_links(data, agreement, release):
    pins = release["files"]
    for name in ("Plan.md", "Review.md", "Accounts.csv", "Agreement.json"):
        _require(pins[name] == SOURCES["ideas/round27/" + name], "Release discrepancy")
    for name in ("Accounts.csv", "Reviews.csv", "Sales.csv"):
        _require(agreement["files"][name] == pins[name] == pins["retest/" + name],
                 "Primary receipt mismatch")
        _require(agreement["critic"][name] == pins["critic/" + name],
                 "Independent receipt mismatch")
    for key, name in (("critic_freeze", "critic/Frozen-v2.json"), ("freeze", "Freeze.json"),
                      ("primary", "retest/Receipt.json"), ("schedule", "breadth/Choices.csv"),
                      ("program", "check.py")):
        _require(agreement[key] == pins[name], "Mismatched review record")
    _require("Start August 1, 2025 (487 days) and independently August 1, 2026 (122 days), "
             "both through November 30, 2026 inclusive UTC" in data["Plan.md"], "Unexpected dates")
    _require("August 1, 2025 through November 30, 2026 UTC" in data["Review.md"]
             and "August 1, 2026 restart" in data["Review.md"], "Review dates differ")
    _require(release["original_days"] == _DAYS["full"] and release["restart_days"] == _DAYS["restart"]
             and release["overlapping"] is True and release["historical"] is True, "Calendar mismatch")
    _require(agreement["proven_joint_receipts"] == release["proven_joint_receipts"] == 0
             and agreement["new_quote_pairs"] == release["new_quote_pairs"] == 0
             and agreement["accepted_for_live_use"] is False, "Changed scope")


def _flags(row):
    cash, passive, control, best, asset = (
        Decimal(row[k]) for k in ("cash", "passive", "control", "no_best", "no_asset"))
    _require(all(v.is_finite() for v in (cash, passive, control, best, asset)), "Unknown settlement")
    _require(row["missing"] == row["unresolved"] == "0" and row["problem"] == ""
             and Decimal(row["outstanding_debit"]) == 0 and Decimal(row["remaining_cash"]) == cash,
             "Incomplete settlement")
    return dict(cash=cash > 8, passive=cash > passive, control=cash > control,
                no_best=best > 8, no_asset=asset > 8, sales=int(row["sales"]) >= 100)


def _audit(data):
    agreement = json.loads(data["Agreement.json"])
    release = json.loads(data["Release.json"])
    _check_links(data, agreement, release)
    cases = list(csv.DictReader(io.StringIO(data["Accounts.csv"]), strict=True))
    expected = {"|".join(k) for k in product(_DAYS, ("kucoin", "binance"), ("0", "200"))}
    _require(len(cases) == release["cases"] == len(expected) == 8 and
             set(agreement["comparisons"]) == expected, "Case coverage mismatch")
    results = {w: dict.fromkeys((*_FIELDS, "extra"), 0) for w in _DAYS}
    sales = 0
    for row in cases:
        w = row["window"]
        key = "|".join((w, row["feed"], row["micro"]))
        _require(key in expected, "Repeated or unknown account")
        expected.remove(key)
        comparison = agreement["comparisons"][key]
        flags = _flags(row)
        _require(Decimal(row["cash"]) - Decimal(row["control"]) == Decimal(comparison["delta"]),
                 "Exact control difference disagrees")
        _require(comparison["counts"]["bought"] == int(row["sales"]) and
                 sum(comparison["counts"].values()) == _DAYS[w]*4, "Review count mismatch")
        sales += int(row["sales"])
        # The original protocol tests omissions and the sales minimum only for full accounts.
        reviewed = {label: flags[k] for k, label in _FIELDS.items()
                    if w == "full" or k in ("cash", "passive", "control")}
        tests = comparison["tests"]
        _require(tests.keys() == reviewed.keys() and all(tests[k] is v for k, v in reviewed.items()),
                 "Recorded test differs")
        for name, passed in flags.items():
            results[w][name] += passed
        if row["micro"] == "200":
            results[w]["extra"] += flags["cash"]
    _require(not expected and agreement["verified"] == dict(Accounts=8, Reviews=sum(_DAYS.values())*16,
             Sales=sales) and sales == release["previously_priced_sales"] == 907, "Totals differ")
    _require(agreement["passed"] is release["passed"] is False and results["full"]["control"] < 4,
             "Original rejection not preserved")
    return dict(round=27, **results, review=(
        "Release and independent record agree on 8 historical accounts, 9,744 reviews and 907 sales. "
        "The restart overlaps. Its omission and sales tests are derived here. "
        "No timely joint feed receipts were proven."))


def proof() -> dict:
    with localcontext() as ctx:
        ctx.prec = 50
        return _audit(_read())
