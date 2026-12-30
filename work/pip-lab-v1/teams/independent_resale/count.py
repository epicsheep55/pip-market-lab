"""Independent count-only review of the public watch-only resale protocol."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import Counter
from dataclasses import dataclass, replace
from decimal import Decimal
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PUBLIC = HERE.parents[3] / "outputs/crypto_consensus/runtime/mainnet"
PIN = HERE.parent / "brief29_review/restart/receipt.json"
LAB = HERE.parents[1]
DOCS = LAB / "runs/brief29/resale"
START, STOP = 1798562874, 1798570385
END = STOP + 3300
TWO_FEES = 6200
ROLES = frozenset(("WHALE_TRACKER DEV_WATCHER RUG_GUARD X_SENTIMENT VOLUME_ANALYST "
                   "LIQUIDITY_WARDEN TG_SCANNER MIGRATION POSITION_SIZER SNIPER_EXEC "
                   "EXIT_MANAGER MACRO_CHIEF").split())
JOINT = {"WHALE_TRACKER", "VOLUME_ANALYST"}
PROGRAM_TYPES = {
    "3df99733e34ba92be4040448ef74357301e4e05f072dad52fc401f17e9834285": "SPL",
    "06999b8576fcb62a40a8d20f785fc4ebefefb25ac11415a8ad1e99415edfb976": "Token-2022",
}
WINDOWS = {"15-30": (900, 1800), "45-55": (2700, 3300)}


def insist(condition, msg="validation failed"):
    if not condition:
        raise ValueError(msg)


def number(a):
    return type(a) is int or type(a) is Decimal and a.is_finite()


def identify(r):
    e = r["evidence"]
    key = tuple(e[k] for k in ("mint", "pair", "quote_mint", "dex_id", "token_program"))
    insist(all(type(k) is str and k and k == k.strip() for k in key), "empty identifier")
    insist(key[0] == r["mint"], "summary mint mismatch")
    label = PROGRAM_TYPES.get(sha256(key[-1].encode()).hexdigest())
    insist(label and r["token_program"] == label, "unrecognized or inconsistent program")
    return key


def review(r):
    insist(r["mode"] == r["source"] == "live" and r["reference_only"] is True)
    insist(r["roster"] == "flip12-v1" and r["event"] == "skip" and
           r["entered"] is False and r["approved"] is False and r["faults"] == [])
    insist(type(r["cycle"]) is int and r["cycle"] > 0)
    votes = r["votes"]
    insist(len(votes) == 12 and {v["agent"] for v in votes} == ROLES)
    insist(all(v["vote"] in {"YES", "NO"} for v in votes))
    affirmative = {v["agent"] for v in votes if v["vote"] == "YES"}
    insist(len(affirmative) == r["yes"])
    return JOINT <= affirmative


def unavailable(status):
    if not isinstance(status, str):
        return "missing_status"
    if "safety check" in status:
        return "safety_skip"
    if "independent sale" in status:
        return "recent_sale_not_verified"
    if "account is unavailable" in status:
        return "account_skip"
    if "chart check failed" in status:
        return "chart_deferred"
    if "unsupported venue or quote asset" in status:
        return "unsupported_venue_or_quote"
    if "exceeds" in status and "cap" in status:
        return "entry_above_cap" if "on entry" in status else "exit_above_cap"
    if "pool" in status:
        return "pool_unverified"
    if "preview" in status:
        return "preview_unverified"
    if "timed out" in status:
        return "timed_out"
    return "other_incomplete"


@dataclass(frozen=True, repr=False)
class Lot:
    requested: F
    units: int
    cost: int
    minimum: int
    rate: F
    unbound: bool
    precision: int | None

    @property
    def debit(self):
        return self.cost * max(1, self.rate) + TWO_FEES

    @property
    def back(self):
        return self.minimum * min(1, self.rate)

    @property
    def affordable(self):
        return 420000 <= self.cost <= 800000 and self.debit <= 800000


def screen(r):
    e = r["evidence"]
    p = r["plan"]
    if e.get("quote_full") is not True or e.get("quote_status") != "verified":
        return None, unavailable(e.get("quote_status"))
    if not (e["pair"] == e.get("quote_pool") and e["mint"] == e.get("quote_mint_in_scope")
            and e["dex_id"] == "pumpswap"):
        return None, "binding"
    ts = (e.get("quote_at"), e.get("exit_quote_at"), r["at"])
    if not all(number(x) and 1 <= x <= 23_000_000_000 for x in ts):
        return None, "invalid_time"
    buy, sell, at = map(F, ts)
    if not (buy <= sell <= at and sell-buy <= 12 and at-buy <= 60):
        return None, "stale_or_unordered"
    raw = [e.get(k) for k in ("entry_quote_raw", "tokens_quote_raw", "return_quote_raw")]
    if not all(type(x) is int and 0 < x < 2**64 for x in raw):
        return None, "invalid_amount"
    principal, units, minimum = raw
    if not number(p.get("amount")) or F(p["amount"]) * 1000000 != principal:
        return None, "principal_mismatch"
    if not number(e.get("impact_pct")) or not 0 <= e["impact_pct"] <= 100:
        return None, "invalid_impact"
    if e["impact_pct"] > 1:
        return None, "impact_above_one_percent"
    rate = e.get("quote_usdc_price", False)
    if rate is not None and not (number(rate) and F(995,1000) <= F(rate) <= F(1005,1000)):
        return None, "invalid_rate"
    if not (number(p.get("gas_usd")) and 0 <= F(p["gas_usd"]) <= F(1,10)):
        return None, "invalid_network_estimate"
    scale = e.get("mint_decimals")
    if scale is not None and not (type(scale) is int and 0 <= scale <= 255):
        return None, "invalid_precision"
    return Lot(buy, units, principal, minimum, 1 if rate is None else F(rate),
               rate is None, scale), None


@dataclass(frozen=True, repr=False)
class Visit:
    clock: F
    cycle: int
    key: tuple
    quote: Lot | None
    issue: str | None
    joint: bool
    chart: bool


def load():
    data = []
    for file in PUBLIC.glob("decisions*.jsonl"):
        with file.open("rb") as f:
            for line in f:
                r = json.loads(line, parse_float=Decimal)
                if not START <= r["at"] < END:
                    continue
                data.append((r["at"], line))
    data.sort(key=lambda v: v[0])
    source = sha256()
    full = sha256()
    for at, line in data:
        if at < STOP:
            source.update(line)
        full.update(line)
    pin = json.loads(PIN.read_bytes())
    insist(sum(t < STOP for t, _ in data) == 667, "missing frozen review")
    insist(source.hexdigest() == pin["retained_lines_sha256"], "changed frozen review")
    visits = []
    for _, line in data:
        r = json.loads(line, parse_float=Decimal)
        key, joint = identify(r), review(r)
        q, issue = screen(r)
        visits.append(Visit(F(r["at"]), r["cycle"], key, q, issue, joint,
                            r["sniper_trigger"] == "Entry trigger met"))
    data.clear()
    return visits, source.hexdigest(), full.hexdigest()


def outcome(a, b):
    if b.cycle <= a.cycle:
        return "cycle"
    if b.quote is None:
        return "unusable"
    x, y = a.quote, b.quote
    if y.requested <= a.clock:
        return "request_before_decision"
    if None not in (x.precision, y.precision) and x.precision != y.precision:
        return "precision_mismatch"
    if y.units > x.units:
        return "larger"
    width = "exact" if y.units == x.units else "partial"
    return width + ("_positive" if y.back > x.debit else "_unproven")


def follow(rows, anchors, low, high):
    clocks = [v.clock for v in rows]
    identity_times = Counter((v.key, v.clock) for v in rows)
    results, causes, audit = Counter(), Counter(), Counter()
    for a in anchors:
        # Apply the cap first. Do not evaluate matches for over-budget anchors.
        if not a.quote.affordable:
            results["outside_budget"] += 1
            continue
        if identity_times[a.key, a.clock] != 1:
            results["anchor_tie"] += 1
            continue
        i, j = bisect_left(clocks, a.clock + low), bisect_right(clocks, a.clock + high)
        eligible = [v for v in rows[i:j] if v.key == a.key]
        # Second independent selection over the full chronology, without indexing.
        first = min((r for r in rows if low <= r.clock-a.clock <= high
                     and all(k == s for k,s in zip(a.key, r.key, strict=True))),
                    default=None, key=lambda r:r.clock)
        insist(first is next(iter(eligible), None), "first matching visit differs")
        audit["first_visit_checks"] += 1
        audit["additional_reviews_ignored"] += max(0, len(eligible)-1)
        if first is None:
            results["absent"] += 1
            continue
        audit["matched"] += 1
        if identity_times[a.key, first.clock] != 1:
            results["followup_tie"] += 1
            continue
        klass = outcome(a, first)
        results[klass] += 1
        if klass == "unusable":
            causes[first.issue] += 1
            audit["would_change_coverage_if_skipped"] += any(r.quote for r in eligible[1:])
        if klass == "larger" or klass.startswith(("exact_", "partial_")):
            audit["comparisons_using_parity"] += a.quote.unbound or first.quote.unbound
            audit["explicit_precisions_checked"] += None not in (a.quote.precision, first.quote.precision)
    insist(sum(results.values()) == len(anchors) and sum(causes.values()) == results["unusable"])
    return {"results":results, "first_quote_issues":causes, "match_audit":audit}


def measurement():
    rows, digest, full = load()
    source = [v for v in rows if v.clock < STOP]
    ticks = [START] + [v.clock for v in rows] + [END]
    cycles = [v.cycle for v in rows]
    by_asset_cycle = Counter((v.key[0], v.cycle) for v in rows)
    on_pool = Counter((v.key, v.clock) for v in rows)
    insist(max(by_asset_cycle.values()) == 1, "duplicate asset and cycle")
    insist(all(0 <= b-a <= 1 for a,b in zip(cycles, cycles[1:])), "cycle coverage unavailable")
    insist(all(0 <= b-a <= 60 for a,b in zip(ticks, ticks[1:])), "gap over one minute")
    eligible = [v for v in source if v.quote]
    cheap = [v for v in eligible if 100*(v.quote.back-TWO_FEES) >= 95*v.quote.cost*max(1,v.quote.rate)]
    anchors = [v for v in cheap if v.chart]
    insist((len(eligible),len(cheap),len(anchors),len({v.key[0] for v in anchors})) == (27,25,12,6))
    count = {}
    for label, subset in (("all",anchors), ("inside",[v for v in anchors if v.quote.affordable]),
                          ("outside",[v for v in anchors if not v.quote.affordable])):
        count[label] = {"reviews":len(subset), "assets":len({v.key[0] for v in subset}),
                        "joint_votes":sum(v.joint for v in subset),
                        "assumed_parity":sum(v.quote.unbound for v in subset),
                        "distinct_sizes":len({v.quote.cost for v in subset})}
    return {
        "source_sha256":digest, "combined_sha256":full,
        "protocol_sha256":{name:sha256((DOCS/name).read_bytes()).hexdigest() for name in ("Plan.md","Labels.md")},
        "reader_sha256":sha256(Path(__file__).read_bytes()).hexdigest(),
        "coverage":{"original":len(source),"later":len(rows)-len(source),"total":len(rows),
                    "continuous_cycles":len(set(cycles)), "missing_cycles":0,
                    "gaps_over_one_minute_including_edges":0,
                    "coincident_clock_groups":sum(n>1 for n in Counter(ticks[1:-1]).values()),
                    "coincident_rows":sum(n for n in Counter(ticks[1:-1]).values() if n>1),
                    "coincident_pool_groups":sum(n>1 for n in on_pool.values()),
                    "duplicate_asset_cycles":0},
        "anchors":count,
        "windows":{name:follow(rows, anchors, *span) for name,span in WINDOWS.items()}
    }


if __name__ == "__main__":
    insist(sys.version_info[:2] == (3,12))
    payload = (json.dumps(measurement(), indent=2, sort_keys=True)+"\n").encode()
    receipt = HERE / "Independent.json"
    if receipt.exists():
        insist(receipt.read_bytes() == payload, "frozen result changed")
    else:
        with receipt.open("xb") as dst:
            dst.write(payload)
    print("Independent receipt verified.")
