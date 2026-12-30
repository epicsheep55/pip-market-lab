"""Change-only check of the earlier nine rules and the tenth archived summary."""
from decimal import Decimal
from hashlib import sha256
from itertools import product
import json
from pathlib import Path


_BASE = "work/pip-lab-v1/progress50/"
SOURCES = {
    _BASE+"ops/Ninth.json": "9a4ef0b4e93e197f31d48e90f6fd9f090d27238ed31a6a8afc474b982c3e4fa9",
    _BASE+"ops/Eleventh.json": "d7e0ba85ccd2f012c28afc1df33abfdd38bd67e60cf4a7ab86e8bc35601b955a",
    _BASE+"ideas/round47/Release.json": "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c",
    _BASE+"ideas/round47/Review.md": "e88ef621ca7d195bd1f51957ec5d086364c8414a1e86664157eef9f59063f3f2",
}
WINDOWS = {"full": 487, "restart": 122}
DENOMINATORS = dict(cash=40, extra=20, no_best=40, no_asset=40, no_month=40,
                    control=36, passive=40, sales=40)


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _read():
    root = Path(__file__).resolve().parents[6]
    data = {}
    for path, expected in SOURCES.items():
        raw = (root / path).read_bytes()
        _require(sha256(raw).hexdigest() == expected, "Historical source changed")
        data[path.removeprefix(_BASE)] = json.loads(raw) if path.endswith(".json") else raw.decode()
    for name in data.keys() - {"ops/Eleventh.json"}:
        _require(data["ops/Eleventh.json"]["inputs"][name] == SOURCES[_BASE+name],
                 "Comparison refers to different historical inputs")
    return data


def _tenth(data):
    """Count thresholds in the published summary, without replaying any prices."""
    release = data["ideas/round47/Release.json"]
    review = data["ideas/round47/Review.md"]
    detail = data["ops/Eleventh.json"]["new_rule"]
    required = {"|".join(x) for x in product(WINDOWS, ("kucoin", "binance"), ("0", "200"))}
    _require(detail.keys() == required and release["cases"] == 8, "Incomplete tenth study")
    _require(release["original_days"] == 487 and release["restart_days"] == 122
             and release["overlapping"] is True, "Mismatched calendars")
    _require(release["above_passive"] == 8 and release["full_beat_daily"] == 0
             and "The late restarts beat all three comparisons" in review, "Control review changed")
    counts = {w: dict.fromkeys(DENOMINATORS, 0) for w in WINDOWS}
    for key, row in detail.items():
        window, _, fee = key.split("|")
        cash = Decimal(row["cash"]) > 8
        flags = dict(cash=cash, extra=cash and fee == "200", passive=True, control=window=="restart",
                     sales=row["sales"] >= 100, no_best=Decimal(row["without_sale"]) > 8,
                     no_month=Decimal(row["without_month"]) > 8, no_asset=Decimal(row["without_top"]) > 8)
        _require(row["month"] is flags["no_month"] and row["sale"] is flags["no_best"],
                 "Removal results disagree")
        for name, passed in flags.items():
            counts[window][name] += passed
    _require(sum(c["cash"] for c in counts.values()) == release["above_cash"]
             and sum(c["no_month"] for c in counts.values()) == release["above_cash_without_best_month"]
             and counts["full"]["sales"] == release["cleared_full_sales_minimum"], "Release discrepancy")
    return counts


def proof(model, html):
    data = _read()
    old = data["ops/Ninth.json"]["stats"]
    latest = data["ops/Eleventh.json"]
    current = model["history"]
    additions = _tenth(data)
    _require(len(old) == 10 and current.keys() == old.keys() | {"47"}
             and sorted(model["order"]) == sorted(current), "Wrong historical menu")
    _require(all(current[k] == old[k] for k in old if k != "0"), "Earlier method changed")
    totals = {}
    for window, days in WINDOWS.items():
        previous, combined = old["0"][window], current["0"][window]
        _require(previous["cases"] == 36 and previous["daily_cases"] == 32
                 and combined["cases"] == 40 and combined["daily_cases"] == 36
                 and combined["days"] == days, "Historical denominator changed")
        _require(current["47"][window]["counts"] == additions[window], "Wrong tenth-rule results")
        for method in current.keys() - {"0"}:
            cell = current[method][window]
            fields = DENOMINATORS.keys() - ({"control"} if method == "daily" else set())
            _require(cell["days"] == days and cell["cases"] == 4 and "daily_cases" not in cell
                     and cell["counts"].keys() == fields, "Invalid self-comparison or rule coverage")
            for metric, n in cell["counts"].items():
                _require(type(n) is int and 0 <= n <= (2 if metric == "extra" else 4), "Invalid case count")
        totals[window] = {}
        for metric, denominator in DENOMINATORS.items():
            value = previous["counts"][metric] + additions[window][metric]
            total = sum(current[k][window]["counts"].get(metric, 0) for k in current if k != "0")
            _require(0 <= value == total <= denominator and type(combined["counts"].get(metric)) is int
                     and combined["counts"][metric] == value, "Combined totals disagree")
            totals[window][metric] = total
    _require(latest["stats"] == current and latest["step_credit"] == latest["verified_trades"] == 0
             and latest["live_authority"] is False, "Historical scope changed")
    _require(all(model["steps"][i]["gone"] == 0 for i in (1, 2, 3, 4)), "Mixed historical credit")
    for literal in ("if(!(key in t.counts))continue;",
                    "b=key==='extra'?t.cases/2:key==='control'&&t.daily_cases?t.daily_cases:t.cases;",
                    "Comparisons with the daily rule omit the daily rule itself.",
                    "30 of 40 grew after costs.", "Five of 40 finished ahead.",
                    "Daily led all 36 matched full-period comparisons by ending cash."):
        _require(literal in html, "Changed historical display or denominator")
    return dict(result="All 16 counts match the previous nine rules plus the tenth.",
                issues=[], counts=totals, tenth=additions, denominators=DENOMINATORS.copy(),
                note="Both starts use the same end date. The four daily cases never compare to themselves.")
