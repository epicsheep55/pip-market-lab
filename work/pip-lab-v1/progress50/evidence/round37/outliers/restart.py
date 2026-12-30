"""Reconcile reviewed historical counts without opening a trade ledger or prices."""
import csv
import hashlib
import json
from datetime import date
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SOURCES = {
    "evidence/round31/Evidence.json": "d420f5e5aab501ddd2a636aabb358e63da7e089bd550a3434eea04704dab2ffb",
    "evidence/round21/Attribution.csv": "8220bc78d49947dacf123a413eb9a9a7b5da687e3c8714f78f73d44aba2463fb",
    "source/Accounts.csv": "6cbf4b86f02b315da5ca07309f7604668a5e5f1be5b58ed8fcc8a8d23534c112",
    "source/Agreement.json": "a1f2e7d20fa3356943ccc740ae271965bf89cef88d4ef2cae295a238c163bec3",
    "source/Receipt.json": "74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9",
    "source/Choices.json": "ce97131c58ebc7d38140ebe2793599f4d84fd0c97b925e1ded0e4f76274d413c",
    "source/README.md": "2a28156948d629f0e36a23c91f835613ac9a205176dbc86e9cf571b11a6b94dd",
}


def _require(test):
    if not test:
        raise ValueError("Historical summary counts or inputs disagree")


def _load(name):
    raw = (ROOT / name).read_bytes()
    _require(hashlib.sha256(raw).hexdigest() == SOURCES[name])
    if name.endswith(".json"):
        return json.loads(raw)
    if name.endswith(".csv"):
        return list(csv.DictReader(raw.decode("utf-8").splitlines()))
    return raw.decode("utf-8")


def _union(left, right, shared):
    _require(all(type(n) is int for n in (left, right, shared)) and 0 <= shared <= min(left, right))
    return left + right - shared


def proof():
    retained = _load("evidence/round31/Evidence.json")
    agreement = _load("source/Agreement.json")
    receipt = _load("source/Receipt.json")
    calendar = _load("source/Choices.json")["overlap"]
    text = _load("source/README.md")
    _require("August 1, 2025 through November 30, 2026 UTC" in text
             and "restarts August 1 through November 30, 2026" in text
             and "No new verified round trip" in text)
    _require(agreement["primary"] == SOURCES["source/Receipt.json"]
             and agreement["attribution"] == SOURCES["evidence/round21/Attribution.csv"]
             and receipt["files"]["Accounts.csv"] == SOURCES["source/Accounts.csv"])

    # The restart uses a suffix of the same UTC grid in every configuration.
    venues = ("kucoin","binance")
    windows = ("full","restart")
    modes = ("daily","continuation")
    terms = set(product(venues,venues,modes,("0","200")))
    counts = {window:{} for window in windows}
    for r in _load("source/Accounts.csv"):
        key = tuple(r[k] for k in ("signal","execution","mode","micro"))
        _require(r["window"] in counts and r["missing"] == r["unresolved"] == "0")
        current = counts[r["window"]]
        _require(key not in current and int(r["sales"]) >= 0)
        current[key] = int(r["sales"])
    _require(all(counts[w].keys() == terms for w in windows))
    full, rest = (sum(counts[w].values()) for w in windows)
    slots = [calendar[w]["dates"] for w in windows]
    _require(slots == [(date(2026,12,1)-date(y,8,1)).days * 4 for y in (2025,2026)])
    _require(agreement["full"] == len(terms) and agreement["accounts"] == 2*len(terms))
    _require(agreement["reviews"] == sum(slots)*len(terms))
    _require(agreement["sales"] == full+rest == receipt["sizes"]["Sales"])

    # Only the reviewed matched case establishes exact restart overlap at lot level.
    match = retained["calculator"]
    base = ("kucoin","kucoin","daily","0")
    _require(tuple(match["case"][k] for k in ("signal","execution","mode","micro")) == base)
    a,b = (counts[w][base] for w in windows)
    shared = match["shared_decision_symbol"]
    n = _union(a,b,shared)
    _require((a,b,a+b,n,b-shared) == tuple(match[k] for k in
             ("full_sales","restart_sales","summed_sales","distinct_decision_symbol","restart_only")))
    _require(shared == match["shared_entry_exit_units"] == b and match["fresh_trades"] == 0)

    # Changing policy or price source changes the key used to count a repeat.
    policies = retained["outliers"]["historical_kucoin_full_base"]
    longer = counts["full"]["kucoin","kucoin","continuation","0"]
    common = policies["shared_decision_and_entry"]
    same_exit = common - policies["different_exit_times"]
    _require(0 <= same_exit <= common)
    bridge, = [r for r in _load("evidence/round21/Attribution.csv")
               if (r["window"],r["mode"],r["micro"]) == ("restart","daily","0")]
    both = int(bridge["matched_entries"])
    same_units = int(bridge["units_exit"])
    _require(0 <= same_units == int(bridge["units"]) <= both == int(bridge["exits"]))
    other = counts["restart"]["binance","binance","daily","0"]
    return {
        "source_study": dict(full_accounts=len(terms), restart_accounts=len(terms),
                             full_sale_rows=full, restart_sale_rows=rest,
                             distinct_review_slots=slots[0], repeated_restart_slots=slots[1],
                             distinct_all_sale_events=None, fresh_closures=match["fresh_trades"]),
        "kucoin_daily_base": dict(full=a, restart=b, combined_rows=a+b,
                                  same_decision_asset_entry_exit_units=shared,
                                  distinct_events=n, restart_only=b-shared),
        "kucoin_full_base_two_exit_policies": dict(shared_entries=common,
            changed_exits=common-same_exit, same_exit_time=same_exit,
            distinct_decision_asset_entry=_union(a,longer,common),
            distinct_including_exit_time=_union(a,longer,same_exit)),
        "daily_base_restart_two_feeds": dict(shared_entries=both, same_exit_times=both,
            different_units=both-same_units, same_units_and_exit=same_units,
            distinct_entries=_union(b,other,both), distinct_including_units=_union(b,other,same_units)),
        "limit": "These overlapping historical comparisons cannot be added. Matching dates can "
                 "hide different lots or exits. Aggregate account totals cannot identify every repeat. "
                 "No restart provides unseen observations."
    }
