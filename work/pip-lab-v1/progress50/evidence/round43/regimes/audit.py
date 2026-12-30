"""Separate archived comparison cases, sale rows and prospective paper-trade credit."""
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path


_ROOT = Path(__file__).resolve().parents[3]
SOURCES = {
    "evidence/round37/Status.json": "74f428284c1b05ca93f6b0c2f9f3136196206ebbce161121a10451bc199c3ba3",
    "evidence/round39/Comparison.json": "3f029535e3c3e99138835f498c26ff2620c9cc02b6dbf2d31ed9cfcbeeb4f770",
    "evidence/round39/Evidence.json": "3580cf4eabfad6a761849c63760db90ed3869487f8a2bd979fbbadaf5d34ef42",
    "evidence/round41/Comparison.json": "2163f9fa060124352f464ade64a54fee62308aa741f78010b16b8bfa0ba4a38a",
    "evidence/round41/Evidence.json": "d126208ddade68a095d223336fab9e6f7def1933ab8fed4390d9de5c5d8b8d46",
}
_WINDOWS = ("full", "restart")
_FEEDS = {"kucoin", "binance"}
_PAIR_KEYS = {(f, m) for f in _FEEDS for m in (0, 200)}


def _require(test, why):
    if not test:
        raise ValueError(why)


def _read():
    docs = {}
    for name, expected in SOURCES.items():
        path = _ROOT / name
        _require(path.resolve() == path and path.is_relative_to(_ROOT), "Unexpected summary path")
        data = path.read_bytes()
        _require(sha256(data).hexdigest() == expected, "Retained summary changed")
        docs[name] = json.loads(data)
    return docs


def _dates(ideas, daily):
    periods, windows = ideas["periods"], daily["windows_utc"]
    _require(windows["end_exclusive"] is True, "Unknown date boundary")
    dates = {}
    for window in _WINDOWS:
        start, end = windows[window]
        p = periods[window]
        _require((start, end) == (p["start"], p["end"])
                 and daily["months"][window + "_start_utc"] == start + "T00:00Z"
                 and daily["months"]["end_exclusive_utc"] == end + "T00:00Z", "Date mismatch")
        dates[window] = set(range(date.fromisoformat(start).toordinal(), date.fromisoformat(end).toordinal()))
        _require(len(dates[window]) == p["days"] > 0, "Incorrect study length")
    overlap = len(dates["restart"] & dates["full"])
    _require(overlap == periods["shared_days"] == len(dates["restart"])
             and periods["new_days"] == 0, "Restart overlap changed")
    return dict(full_start=periods["full"]["start"], restart_start=periods["restart"]["start"],
                end_exclusive=periods["full"]["end"], full_days=len(dates["full"]),
                restart_days=len(dates["restart"]), shared_days=overlap, new_days=0)


def _sales(ideas, daily, counts):
    pairs = daily["months"]["pairs"]
    _require(len(pairs) == 4 and {(r["feed"], r["micro"]) for r in pairs} == _PAIR_KEYS,
             "Daily pairs incomplete")
    totals = {w: 0 for w in _WINDOWS}
    duplicates = 0
    for pair in pairs:
        _require(pair["full_sales"] == pair["prior_sales"] + pair["full_overlap_sales"]
                 and pair["restart_sales"] == pair["full_overlap_sales"] == pair["same_purchases"]
                 == pair["same_exits"] == pair["same_units"] == pair["economic_duplicates"]
                 and pair["changes"] == [], "Unverified repeat purchases or sales")
        duplicates += pair["economic_duplicates"]
        for w in _WINDOWS:
            key = f"{w}|{pair['feed']}|{pair['micro']}"
            rows = daily["regimes"][key]
            _require(pair[w + "_sales"] == rows["sales"] == rows["purchases"]
                     and rows["unresolved"] == rows["missing"] == 0, "Sale count mismatch")
            _require(Decimal(pair[w + "_end"]) == Decimal(ideas["benchmarks"][key]["control"]),
                     "Unmatched historical daily benchmark")
            totals[w] += rows["sales"]
    _require(sum(totals.values()) == daily["calculator"]["sales"], "Inconsistent daily total")
    for w in _WINDOWS:
        _require(counts[w]["sales"] == daily["progress_bars"][w]["at_least_100"]
                 == sum(p[w + "_sales"] >= 100 for p in pairs)
                 and counts[w]["cash"] == daily["progress_bars"][w]["above_cash"]
                 and daily["denominators"]["sales"] == 4, "Daily denominator mismatch")
    return dict(full_sale_rows=totals["full"], restart_sale_rows=totals["restart"],
                duplicate_restart_rows=duplicates, cases_per_window=len(pairs),
                full_cases_above_cash=counts["full"]["cash"],
                full_cases_with_100_sales=counts["full"]["sales"],
                restart_cases_with_100_sales=counts["restart"]["sales"])


def _ideas(ideas, daily, counts):
    _require(ideas["tests"]["sales"] == "sales >= 100" and ideas["denominators"]["sales"] == 4
             and counts.keys() == ideas["studies"].keys() and len(counts) == 6,
             "Unexpected Ideas case denominator")
    controls = daily["controls"]
    n = len(counts) * ideas["denominators"]["sales"]
    _require(controls["unique_controls"] == len(ideas["benchmarks"]) == 8
             and controls["uses_per_control"] == len(counts)
             and controls["cases"] == 2 * n == ideas["costs"]["settled"]
             and controls["repeated_uses"] == 2 * n - 8, "Unexpected benchmark reuse")
    answer = dict(trials=len(counts), cases_per_window=n, repeated_control_uses=2 * n - 8)
    for window in _WINDOWS:
        for metric in ("cash", "sales"):
            values = [item[window][metric] for item in counts.values()]
            _require(all(type(v) is int and 0 <= v <= 4 for v in values), "Expected case totals from 0 to 4")
            answer[window + ("_cases_with_100_sales" if metric == "sales" else "_cases_above_cash")] = sum(values)
        _require(answer[window + "_cases_above_cash"] == controls["wins_by_window"][window]["cash"],
                 "Repeated controls disagree")
    return answer


def _verify(docs):
    status = docs["evidence/round37/Status.json"]
    ideas, daily = (docs[f"evidence/round{n}/Evidence.json"] for n in (39, 41))
    _require(status["eligible"] is False and type(status["retained_slots"]) is int
             and status["retained_slots"] == 0,
             "Registration changed. A separate prospective review is required.")
    _require(all(item["live_authority"] is False and type(item["fresh_trades"]) is int
                 and item["fresh_trades"] == 0 for item in (status, ideas, daily))
             and ideas["roadmap_credit"] == daily["operating_credit"] == 0, "Credit disagreement")
    return dict(dates_utc=_dates(ideas, daily),
                daily=_sales(ideas, daily, docs["evidence/round41/Comparison.json"]),
                ideas=_ideas(ideas, daily, docs["evidence/round39/Comparison.json"]),
                excluded=True, fresh_trades=0, fresh_target=100, live_authority=False,
                reason="Historical profits and cases with 100 sales earn no prospective credit. "
                       "All daily restart sales repeat earlier rows within each feed and charge. "
                       "The Ideas counts measure how many historical cases met each threshold. "
                       "No independently retained prospective registration was present.")


def proof():
    return _verify(_read())
