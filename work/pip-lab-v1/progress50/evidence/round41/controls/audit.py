"""Match the six archived trial summaries to exact daily and passive controls."""
import csv
import io
import json
from decimal import Decimal
from hashlib import sha256
from itertools import product
from pathlib import Path


_SOURCE = "source/Accounts.csv"
_PRIOR = "evidence/round39/"
_ROUNDS = ("25", "27", "29", "31", "35", "37")
_WINDOWS = ("full", "restart")
_FEEDS = ("binance", "kucoin")
_FEES = ("0", "200")
_KEYS = {"|".join(t) for t in product(_WINDOWS, _FEEDS, _FEES)}
SOURCES = {
    _SOURCE: "6cbf4b86f02b315da5ca07309f7604668a5e5f1be5b58ed8fcc8a8d23534c112",
    "ideas/round25/Accounts.csv": "3138847117b2c0884c161f7ea4f75a41b44797e9d19db65cc09adff1748d0494",
    "ideas/round27/Accounts.csv": "7cafb61e64e98dcaec7a4e3071d8c88c11c8766149f4c6de1af98e48bca6ed87",
    "ideas/round29/Accounts.csv": "42effa372b3de7a5a32959b4e7c5c155897461485eb52af26fd07bfacdfbbd24",
    "ideas/round31/Accounts.csv": "49a71b6b1f2921d76a078c023802d0a5de619a5b9188da02ee719db767835765",
    "ideas/round35/Accounts.csv": "e841b7f75f29a25753185d97f92c326c835d2bfc44de5439dd6a64da94c99b20",
    "ideas/round37/Accounts.csv": "d10e536304ffd6b29bc22f831af7ddab77cf10b53122022e7eac164a025d016c",
    _PRIOR + "Evidence.json": "3580cf4eabfad6a761849c63760db90ed3869487f8a2bd979fbbadaf5d34ef42",
    _PRIOR + "Comparison.json": "3f029535e3c3e99138835f498c26ff2620c9cc02b6dbf2d31ed9cfcbeeb4f770",
    _PRIOR + "Tests.json": "9c613e9a114626fe56c25a08e479566e34ff5f0e8dbcc80c2c35533bbe3624ae",
}


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _read():
    root = Path(__file__).resolve().parents[3]
    data = {}
    for name, expected in SOURCES.items():
        raw = (root / name).read_bytes()
        _require(sha256(raw).hexdigest() == expected, "Source mismatch " + name)
        data[name] = (json.loads(raw) if name.endswith(".json") else
                      list(csv.DictReader(io.StringIO(raw.decode("utf-8")), strict=True)))
    return data


def _index(rows, daily=False):
    found = {}
    for r in rows:
        if daily and (r["mode"] != "daily" or r["signal"] != r["execution"]):
            continue
        feed = r["execution"] if daily else r["feed"]
        key = "|".join((r["window"], feed, r["micro"]))
        _require(key in _KEYS and key not in found, "Wrong or repeated benchmark key")
        _require(r["missing"] == r["unresolved"] == "0", "Unresolved account")
        if not daily:
            _require(not r["problem"] and Decimal(r["outstanding_debit"]) == 0
                     and Decimal(r["remaining_cash"]) == Decimal(r["cash"]), "Unsettled account")
        found[key] = r
    _require(found.keys() == _KEYS, "Missing account")
    return found


def _pair(row, daily=False):
    amounts = (Decimal(row["cash" if daily else "control"]), Decimal(row["passive"]))
    _require(all(v.is_finite() for v in amounts), "Unknown benchmark")
    return amounts


def _audit(data):
    evidence, comparison, tests = (data[_PRIOR + n + ".json"] for n in ("Evidence", "Comparison", "Tests"))
    _require(tests["comparison"] == SOURCES[_PRIOR + "Comparison.json"]
             and tests["evidence"] == SOURCES[_PRIOR + "Evidence.json"]
             and tests["failed"] == 0 and tests["passed"] == tests["methods"], "Review mismatch")
    _require(comparison.keys() == evidence["studies"].keys() == set(_ROUNDS), "Wrong trial list")
    for w, start, days in (("full", "2025-08-01", 487), ("restart", "2026-08-01", 122)):
        _require(evidence["periods"][w] == dict(start=start, end="2026-12-01", days=days),
                 "Changed start or end")
    controls = _index(data[_SOURCE], daily=True)
    archived = evidence["benchmarks"]
    _require(archived.keys() == _KEYS, "Review coverage mismatch")
    aliases = {}
    for key, source in sorted(controls.items()):
        _require(_pair(source, daily=True) == _pair(archived[key]), "Archived benchmark mismatch")
        aliases[key] = dict(rounds=[], control_wins=[], passive_wins=[])

    totals = {w: dict(control=0, passive=0, cash=0) for w in _WINDOWS}
    fees = dict.fromkeys(_FEES, 0)
    restart_losses = 0
    for trial in _ROUNDS:
        name = f"ideas/round{trial}/Accounts.csv"
        _require(evidence["studies"][trial]["accounts"] == name and
                 tests["retained_inputs"][name] == SOURCES[name], "Wrong account alias")
        wins = {w: dict.fromkeys(totals[w], 0) for w in _WINDOWS}
        for key, row in _index(data[name]).items():
            pair = _pair(controls[key], daily=True)
            _require(_pair(row) == pair, "Trial control or passive mismatch")
            cash = Decimal(row["cash"])
            _require(cash.is_finite(), "Unpriced result")
            restart_losses += row["window"] == "restart" and cash < 8
            aliases[key]["rounds"].append(int(trial))
            fees[row["micro"]] += 1
            for metric, level in zip(("control", "passive", "cash"), (*pair, 8), strict=True):
                if cash > level:
                    wins[row["window"]][metric] += 1
                    totals[row["window"]][metric] += 1
                    if metric != "cash":
                        aliases[key][metric + "_wins"].append(int(trial))
        for w in _WINDOWS:
            _require(all(comparison[trial][w][k] == v for k, v in wins[w].items()),
                     "Reviewed comparison disagrees")
    _require(fees == evidence["costs"]["rows_per_extra_micro_usd_per_side"], "Fee coverage mismatch")
    _require(restart_losses == 24, "Restart loss count changed")
    counts = {}
    for metric in ("control", "passive"):
        all_wins = sum(t[metric] for t in totals.values())
        distinct = sum(bool(a[metric + "_wins"]) for a in aliases.values())
        counts[metric] = dict(wins=all_wins, distinct_keys_beaten=distinct, repeat_wins=all_wins-distinct)
    return dict(cases=sum(fees.values()), unique_controls=len(controls), uses_per_control=len(_ROUNDS),
                repeated_uses=sum(fees.values())-len(controls), wins_by_window=totals,
                wins_by_benchmark=counts, aliases=aliases, cases_by_micro=fees, restart_losses=restart_losses,
                note="Each start, same-feed daily rule and charge identifies one benchmark pair. "
                     "Six trials reuse it. Restart wins over daily all ended below $8.")


def proof() -> dict:
    return _audit(_read())
