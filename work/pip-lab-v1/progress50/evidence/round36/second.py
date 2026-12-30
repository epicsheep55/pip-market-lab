"""PIP-355. Independent second reading of a supplied anonymous projection, never the app.

calculate(rows) rejects malformed and uncovered data. "approved" means the research
market condition only. No record can constitute authorization, a fill or a trade.
"""
from collections import Counter
from datetime import UTC, datetime
from fractions import Fraction
from hashlib import sha256
from math import isfinite
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[2]
PLAN = "e0cd485d42c75b655bf72c30e2006ebbd6f2eded549a37590df4d537a835cd76"
START = int(datetime(2026,12,29,23,23,tzinfo=UTC).timestamp())
END = START + 1800
_MARKET = "dex confirmed source same_mint same_pool covered".split()
_FLAGS = _MARKET + "migration rug macro veto quote route_also exit_skipped".split()
_REASONS = set(("safety no_sale availability chart deferred impact timeout expired cooldown throttled "
                "no_quote http extra_asset bridge split wrong_pool unsupported threshold unverified "
                "malformed invalid inconsistent missing unavailable verified other").split())
_ROUTED = {"route_"+s for s in _REASONS}
_FACTORS = {"approved","macro_missing","market","migration","size","cost","no_fee"} | _ROUTED
_LABELS = {
    "quote_reason":_REASONS,
    "macro_reason":_FACTORS | {"equity","portfolio"},
    "inferred":_FACTORS | {"bound_conversion"},
    "base":{"SOL","USDC","other"},
    "impact_kind":{"none","invalid","missing","above","boundary","unclear"},
    "band":{"unknown","le1","1to2","2to5","5to10","gt10"},
    "side":{"buy","sale","unknown"},
}
_KEYS = set(_FLAGS) | set(_LABELS) | set(
    "i asset pool at cycle migration_at principal fee amount back threshold ceiling".split())


def _need(ok, reason):
    if not ok:
        raise ValueError(reason)


def _time(value):
    _need(type(value) in (int,float) and 0 <= value <= 10**20 and isfinite(value), "invalid time")
    return Fraction(str(value))


def _integer(value, lower=1, limit=2**64):
    return type(value) is int and lower <= value < limit


def _terms(row):
    p, fee = row["principal"], row["fee"]
    _need(_integer(p,1,1_000_001) and _integer(fee,0,1_000_001), "bad principal or fee")
    base = p - p//20   # smallest integer covering at least 95% of the nominal input
    charged = base + fee + fee
    _need(type(row["threshold"]) is int and row["threshold"] == charged, "threshold mismatch")
    if not row["quote"]:
        _need(all(row[key] is None for key in ("back","amount","ceiling")), "unpriced proceeds")
        return None
    _need(row["dex"] and row["base"] in {"SOL","USDC"} and row["quote_reason"] == "verified"
          and row["impact_kind"] == "none" and row["side"] == "unknown"
          and not row["exit_skipped"] and not row["route_also"], "invalid usable evidence")
    _need(_integer(row["amount"]) and row["amount"] == p and _integer(row["back"]), "quote amounts")
    back = row["back"]
    _need(type(row["ceiling"]) is int and row["ceiling"] == (back-base)//2, "fee ceiling")
    return dict(i=row["i"], principal=p, fee=fee, back=back, charged=charged, zero=base,
                pass_charged=back >= charged, pass_zero=back >= base)


def _shape(row, index):
    _need(type(row) is dict and row.keys() == _KEYS, "wrong projection fields")
    _need(type(row["i"]) is int and row["i"] == index, "original order required")
    _need(all(type(row[k]) is bool for k in _FLAGS), "invalid evidence or ballot flags")
    _need(all(type(row[k]) is str and row[k] in options for k,options in _LABELS.items()), "unknown label")
    _need(row["veto"] == (not (row["rug"] and row["macro"])), "veto mismatch")
    _need(row["macro"] == (row["macro_reason"] == "approved"), "macro disagreement")
    band = row["band"]
    _need((band in {"1to2","2to5","5to10","gt10"}) == (row["impact_kind"] == "above")
          and (band == "le1") == (row["impact_kind"] == "boundary"), "impact band")
    _need(all(_integer(row[k]) for k in ("asset","pool","cycle"))
          and row["asset"] != row["pool"], "invalid ordinals")
    at = _time(row["at"])
    _need(START <= at < END, "outside fixed window")
    migration = row["migration_at"]
    fresh = migration is not None and 0 <= at - _time(migration) <= 90
    market = fresh and all(row[k] for k in _MARKET)
    guard = market and row["migration"] and row["rug"]
    approved = guard and row["macro"] and not row["veto"]
    return at,market,guard,approved,_terms(row)


def _group(group):
    markets, sizes, reasons = set(), set(), Counter()
    ready = market_total = permitted = passed = no_charge = changed = 0
    for row, market, guarded, approved, comparison in group:
        markets.add((row["asset"],row["pool"]))
        sizes.add((row["asset"],row["pool"],row["principal"]))
        market_total += market
        permitted += approved
        reasons[row["quote_reason"]] += 1
        if comparison is not None:
            ready += 1
            passed += comparison["pass_charged"]
            no_charge += comparison["pass_zero"]
            changed += comparison["pass_zero"] and not comparison["pass_charged"]
    return dict(rows=len(group),pools=len(markets),repeats=len(group)-len(sizes),
                markets_verified=market_total,usable=ready,blocked_by_fee=ready-passed,
                passed_with_fee=passed,passed_zero_fee=no_charge,changed=changed,
                approved=permitted,reasons=dict(sorted(reasons.items())))


def calculate(rows):
    """Return independent totals and first reviewed market index, without changing any file."""
    plan = ROOT/"steps/window/Plan.md"
    _need(plan.resolve() == plan and sha256(plan.read_bytes()).hexdigest() == PLAN,"changed plan")
    _need(type(rows) is list and rows, "missing observations")
    names, assets, owners, seen = set(), set(), {}, set()
    parsed, times = [], []
    cycle = 0
    for i, row in enumerate(rows):
        at,market,guard,approved,terms = _shape(row,i)
        asset,pool = row["asset"], row["pool"]
        _need(row["cycle"] >= cycle and (not times or at >= times[-1]),"clock or cycle reversed")
        cycle = row["cycle"]
        _need((asset,cycle) not in seen, "duplicate observation")
        seen.add((asset,cycle))
        for label in (asset,pool):
            _need(label in names or label == len(names)+1, "nonoriginal ordinal")
            names.add(label)
        _need(asset not in owners and pool not in assets and owners.setdefault(pool,asset) == asset,
              "inconsistent market ordinals")
        assets.add(asset)
        times.append(at)
        parsed.append((row,market,guard,approved,terms))
    start_gap, end_gap = times[0]-START, END-times[-1]
    gap = max((b-a for a,b in zip(times,times[1:])), default=0)
    _need(start_gap <= 90 and end_gap <= 90 and gap <= 120, "missing time coverage")
    guarded = [item for item in parsed if item[2]]
    qualified = [row["i"] for row,_,_,approved,_ in parsed if approved]
    first = qualified[0] if qualified else None
    sizes = sorted({row["principal"] for row,*_ in guarded})
    return dict(
        coverage=dict(ok=True,start_gap_s=float(start_gap),end_gap_s=float(end_gap),max_gap_s=float(gap)),
        all=_group(parsed),guard=_group(guarded),
        guard50=_group([x for x in guarded if x[0]["principal"] == 500_000]),
        sizes={str(p):_group([x for x in guarded if x[0]["principal"] == p]) for p in sizes},
        first=first,first_50=first is not None and rows[first]["principal"] == 500_000,
        first_usable=first is not None and rows[first]["quote"],
        qualified=qualified,comparisons=[x[4] for x in parsed if x[4] is not None],
        verified_trades=0,live_authority=False)


def decode(data):
    """For the second read only. Detect duplicate members before normal JSON conversion."""
    def obj(items):
        record = dict(items)
        _need(len(record) == len(items),"duplicate member")
        return record
    def constant(_):
        raise ValueError("nonfinite number")
    _need(type(data) is bytes, "expected UTF-8 bytes")
    return json.loads(data.decode("utf-8"), object_pairs_hook=obj, parse_constant=constant)
