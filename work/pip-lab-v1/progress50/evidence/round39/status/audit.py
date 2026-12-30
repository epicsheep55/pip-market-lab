"""Round 37 historical account audit. No quotes, trade rows or other trials."""
import csv
from datetime import date
from decimal import Decimal as D, localcontext
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[3]
SOURCES = {
    "ideas/round37/Plan.md": "819693394e32e5f353533e872a59458520f0894d910c050e5816bb36ce1bc1e5",
    "ideas/round37/Review.md": "f9da5c80e8c9a7a3e690c9bf626d94768e794ba6e6fd10868c16103aa62d3885",
    "ideas/round37/Agreement.json": "f9728dae50503932f71c8ac3534af270e93c66e10ea161ebbbdfe207fef9543c",
    "ideas/round37/Release.json": "5bde6a05dde7eb42101d04f8d643d4a8c989ab5818f5dbf921ae2fc09e6a10ca",
    "ideas/round37/Accounts.csv": "d10e536304ffd6b29bc22f831af7ddab77cf10b53122022e7eac164a025d016c",
}
_DAYS = {name: (date(2026, 12, 1) - date(year, 8, 1)).days
         for name, year in (("full", 2025), ("restart", 2026))}
_KEYS = {(window, feed, micro) for window in _DAYS
         for feed in ("kucoin", "binance") for micro in ("0", "200")}
_METRICS = ("cash", "passive", "control", "no_best", "no_asset", "sales", "extra")


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _load():
    records = {}
    for name, pin in SOURCES.items():
        path = ROOT / name
        _require(path == path.resolve() and path.is_relative_to(ROOT), "unexpected source path")
        raw = path.read_bytes()
        _require(sha256(raw).hexdigest() == pin, "sealed source changed " + name)
        records[path.name] = json.loads(raw) if path.suffix == ".json" else raw.decode("utf-8")
    return records


def _metadata(records):
    release, agreement = records["Release.json"], records["Agreement.json"]
    files = release["files"]
    for name, pin in SOURCES.items():
        if not name.endswith("/Release.json"):
            _require(files[Path(name).name] == pin, "release does not bind the audited record")
    _require(release["agreement"] == files["Agreement.json"]
             and agreement["files"]["Accounts.csv"] == files["Accounts.csv"]
             and agreement["critic"]["Accounts.csv"] == files["critic/Accounts.csv"]
             and agreement["critic"]["Accounts.csv"] != files["Accounts.csv"]
             and agreement["critic_receipt"] == files["critic/Receipt.json"]
             and agreement["critic_freeze"] == files["critic/Arithmetic.json"]
             and agreement["freeze"] == files["Freeze.json"], "independent pins disagree")
    _require(release["historical"] is True and release["overlapping"] is True
             and agreement["fresh_account_at_both_starts"] is True
             and release["new_market_evidence"] == agreement["new_quote_pairs"] == 0
             and release["accepted_for_live_use"] is agreement["accepted_for_live_use"] is False,
             "historical scope mismatch")
    _require("00:00 UTC on August 1, 2025 (487 days) or August 1, 2026 (122 days), "
             "ending before December 1, 2026" in records["Plan.md"]
             and "August 1, 2025 through November 30, 2026 UTC, 487 days" in records["Review.md"]
             and "August 1, 2026 for the final 122 days" in records["Review.md"]
             and release["original_days"] == _DAYS["full"] and release["restart_days"] == _DAYS["restart"],
             "window dates disagree")
    _require(release["cases"] == 8 and release["key"] == ["window", "feed", "micro"]
             and set(agreement["comparisons"]) == {"|".join(key) for key in _KEYS},
             "unexpected account population")


def _number(text):
    _require(type(text) is str and re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", text), "invalid decimal")
    return D(text)


def _tests(row):
    cash = _number(row["cash"])
    _require(row["micro"] in ("0", "200") and re.fullmatch("[0-9]+", row["sales"]), "bad count or fee")
    return dict(cash=cash > 8, passive=cash > _number(row["passive"]),
                control=cash > _number(row["control"]), no_best=_number(row["no_best"]) > 8,
                no_asset=_number(row["no_asset"]) > 8, sales=int(row["sales"]) >= 100,
                extra=row["micro"] == "200" and cash > 8)


def _reconcile(row, comparison, tests):
    days = _DAYS[row["window"]]
    cash = _number(row["cash"])
    _require(row["missing"] == row["unresolved"] == "0" and row["problem"] == ""
             and _number(row["outstanding_debit"]) == 0 and _number(row["remaining_cash"]) == cash,
             "incomplete ending account")
    _require(comparison["days"] == days and comparison["hours"] == 24 * days
             and sum(comparison["counts"].values()) == days * 4
             and comparison["counts"]["bought"] == comparison["deployment"]["after"]["count"] == int(row["sales"]),
             "review count or sale count mismatch")
    gains = [_number(x) for x in comparison["net_by_symbol"].values()]
    _require(cash == 8 + sum(gains) == 8 + _number(row["gross"]) - _number(row["cost"])
             and cash - _number(row["control"]) == _number(comparison["delta"])
             and cash - max([D(0)] + gains) == _number(row["no_asset"])
             and _number(row["no_best"]) <= cash, "unreconciled account figures")
    expected = dict(above_cash=tests["cash"], above_passive=tests["passive"], above_daily=tests["control"])
    if row["window"] == "full":
        expected.update({key: tests[key] for key in ("sales", "no_best", "no_asset")})
    _require(expected.keys() == comparison["tests"].keys()
             and all(comparison["tests"][k] is v for k, v in expected.items()), "independent test mismatch")


def _audit(records):
    _metadata(records)
    release, agreement = records["Release.json"], records["Agreement.json"]
    counts = {window: dict.fromkeys(_METRICS, 0) for window in _DAYS}
    seen, sales = set(), 0
    reader = csv.DictReader(StringIO(records["Accounts.csv"]), strict=True)
    _require(reader.fieldnames and len(set(reader.fieldnames)) == len(reader.fieldnames), "duplicate columns")
    with localcontext() as context:
        context.prec = 64
        for row in reader:
            key = tuple(row[k] for k in release["key"])
            _require(None not in row and key in _KEYS and key not in seen, "duplicate or unexpected case")
            seen.add(key)
            tests = _tests(row)
            _reconcile(row, agreement["comparisons"]["|".join(key)], tests)
            sales += int(row["sales"])
            for metric, passed in tests.items():
                counts[key[0]][metric] += int(passed)
    _require(seen == _KEYS, "missing case")
    checks = dict(Accounts=len(seen), Reviews=sum(4 * _DAYS[key[0]] for key in seen), Sales=sales)
    _require(checks == agreement["verified"] == release["verified"]
             and release["above_cash"] == sum(x["cash"] for x in counts.values())
             and release["above_passive"] == sum(x["passive"] for x in counts.values())
             and release["full_beat_daily"] == counts["full"]["control"], "release totals disagree")
    return dict(round=37, **counts, review=(
        "Independent agreement covers eight historical accounts. The overlapping restart beat daily "
        "in four cases but trailed cash and passive SOL. Restart removals and sale counts are diagnostics."))


def proof():
    return _audit(_load())
