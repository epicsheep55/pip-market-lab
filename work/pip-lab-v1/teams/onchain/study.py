"""Replay anonymous, published Solana observations. Offline Python 3.12 standard library."""
import argparse
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction as F
import gzip
import json
from statistics import median

import export

HERE = export.HERE
need = export.need
PIN = "8925c5bde836398ca3e80bee3bfd79df935cfb14a4c89969a0ab87106af8f729"
START, STOP = 1798135200, 1798146080
BASE = ("all", "safety", "market", "early", "pull")
HORIZONS = (15, 60)
PAIRS = ("neither", "smart_only", "flow_only", "both")
MASKS = {"smart": 1, "volume": 2, "joint": 3, "smart_depth": 9,
         "volume_depth": 10, "price_depth": 12, "all_four": 15}
BUDGET = 8_000_000
P = 620_000
FACTOR = F("0.9680325452380952")
MICRO_PER_LAMPORT = F("61.29") / 1000
FEE = 50_000 * MICRO_PER_LAMPORT
DEPOSIT = 1_521_825 * MICRO_PER_LAMPORT
PROFILES = (("reuse", 0, 1), ("new", DEPOSIT, 1),
            ("reuse_stress", 0, F("0.99")), ("new_stress", DEPOSIT, F("0.99")))


def load(originals=False):
    raw = gzip.decompress(export.BUNDLE.read_bytes())
    need(export.digest(raw) == PIN, "anonymous extract")
    data = json.loads(raw)
    need(data["design"] == export.PLAN == export.digest((HERE / "Plan.md").read_bytes()), "design")
    need(data["sources"] == export.PINS, "published inputs")
    if originals:
        need(export.encoded(export.build()) == raw, "source reconstruction")
    return data


def rounded(x, places=6):
    return None if x is None else round(float(x), places)


def pct_bounds(hits, missing, n):
    need(0 <= hits <= hits + missing <= n, "bound counts")
    return [rounded(F(v * 100, n), 4) for v in (hits, hits + missing)] if n else None


def mean(numbers):
    return sum(numbers, F(0)) / len(numbers) if numbers else None


def without_best(numbers):
    if len(numbers) >= 2:
        return (sum(numbers) - max(numbers)) / (len(numbers) - 1)


def proceeds(ratio, stress=1):
    need(ratio > 0, "positive price ratio")
    return (P * ratio * FACTOR * stress) // 1


def net_cash_micro(ratio, held=0, stress=1):
    return proceeds(ratio, stress) - P - 2 * FEE - held


def conditions(held, stress):
    # Cost illustration only. No archived signal has this sized entry and exit.
    debit = P + FEE + held
    initial = proceeds(F(1), stress)
    conservative = min(initial, P * F(97, 100)) - FEE
    minimum_gross = (P + 2 * FEE + held) // 1 + 1
    return dict(debit_usd=rounded(debit / 1e6, 10),
                opening_cap=420_000 <= P and max(debit, 420_000 + FEE + 5_000_000 * MICRO_PER_LAMPORT) <= BUDGET / 10,
                immediate_net_at_least_95pct=initial - 2 * FEE >= P * F(95, 100),
                downside_above_85pct=conservative > debit * F(85, 100),
                positive_cash_minimum_resale_micro=minimum_gross,
                minimum_mark_rise_pct=rounded(100 * (minimum_gross / (P * FACTOR * stress) - 1)))


@dataclass(frozen=True, slots=True)
class Anchor:
    group: str
    minutes: int
    coin: int
    market: int
    at: int
    cycle: int
    observed: int
    price: str
    votes: int
    route: bool
    risks: bool
    approved: bool

    @property
    def key(self):
        return self.minutes, self.cycle, self.coin

    @property
    def mature(self):
        return self.at + self.minutes * 60 + 120 <= STOP


def read_anchors(raw):
    """Opening validation and chronology are independent of endpoint prices."""
    items, previous, by_pool, cases, clocks = [], {}, {}, {}, {}
    last = (START, 0)
    for row in raw:
        x = Anchor(*row[:-1])
        need(x.group in BASE and x.minutes in HORIZONS, "screen")
        need(START <= x.at < STOP and (x.at, x.cycle) >= last and x.cycle >= last[1], "decision order")
        last = (x.at, x.cycle)
        need(0 <= x.at - x.observed <= 90 and F(x.price) > 0, "stale or bad price")
        need(all(type(z) is int and z > 0 for z in (x.coin, x.market, x.cycle)), "identifiers")
        need(by_pool.setdefault(x.market, x.coin) == x.coin, "market mismatch")
        need(0 <= x.votes <= 12 and all(type(b) is bool for b in (x.route, x.risks, x.approved)), "flags")
        need(x.risks is False and x.approved is False, "unsupported approval in reference cohort")
        need(x.group != "market" or x.route, "market screen")
        key = x.group, x.minutes, x.coin
        if key in previous:
            prior = previous[key]
            need(x.at - prior.at >= x.minutes * 60 + 120 and x.cycle > prior.cycle, "repeat or duplicate")
        previous[key] = x
        identity = x.cycle, x.coin
        need(cases.setdefault(identity, row[2:-1]) == row[2:-1], "opening conflict")
        need(clocks.setdefault((x.market, x.observed), F(x.price)) == F(x.price), "price conflict")
        items.append(x)
    return items


def selections(anchors):
    """Only information known at the opening is passed to any selector."""
    sets = {(h, k): [] for h in HORIZONS for k in (*BASE, "first", "repeat", "safety_3plus")}
    seen = set()
    for x in anchors:
        sets[x.minutes, x.group].append(x)
        if x.group == "all":
            key = x.minutes, x.coin
            sets[x.minutes, "repeat" if key in seen else "first"].append(x)
            seen.add(key)
        elif x.group == "safety" and x.votes >= 3:
            sets[x.minutes, "safety_3plus"].append(x)
    return sets


def endpoints(anchors, raw):
    outcomes = {}
    for x, rec in zip(anchors, raw, strict=True):
        later = rec[-1]
        ratio = None
        if later is not None:
            stamp, cycle, elapsed, close, move = later
            horizon = x.minutes * 60
            need(cycle > x.cycle and x.observed < stamp <= STOP, "endpoint order")
            need(horizon <= stamp - x.at <= horizon + 120, "source outside follow-up")
            need(horizon <= F(elapsed) <= horizon + 120, "receipt outside follow-up")
            need(-1 <= F(elapsed) - (stamp - x.at) <= 91, "stale endpoint")
            ratio = F(close) / F(x.price)
            need(ratio > 0 and abs(100 * (ratio - 1) - F(move)) <= F("0.0000000001"), "return")
        need(outcomes.setdefault(x.key, ratio) == ratio, "conflicting follow-up")
    return outcomes


def confirm_source(sets, outcomes, summary):
    need(len(summary) == len(BASE) * len(HORIZONS), "summary count")
    for ref in summary:
        s = sets[int(ref["minutes"]), ref["group"]]
        priced = [x for x in s if outcomes[x.key] is not None]
        ratios = [outcomes[x.key] for x in priced]
        expected = dict(n=len(s), matched=len(priced), pending=0, missing=len(s)-len(priced),
                        mints=len({x.coin for x in s}), matched_tokens=len({x.coin for x in priced}),
                        green=sum(r > 1 for r in ratios), lower=sum(r >= F("1.04") for r in ratios),
                        upper=sum(r >= F("1.17") for r in ratios), risks=sum(x.risks for x in s),
                        approvals=sum(x.approved for x in s), priced_market=sum(x.route for x in s))
        need(all(int(ref[k]) == v for k, v in expected.items()), "published coverage")
        if ratios:
            need(abs((median(ratios) - 1) * 100 - F(ref["median"])) <= F("0.0000000001"), "published median")

def cash_case(ratios, total, held, stress):
    amounts = [net_cash_micro(r, held, stress) / 1_000_000 for r in ratios]
    count = sum(v > 0 for v in amounts)
    return dict(positive=count, bounds_pct=pct_bounds(count, total-len(amounts), total),
                mean_usd=rounded(mean(amounts)), mean_without_best_usd=rounded(without_best(amounts)))


def ledger(n, passed):
    # Gate zero is a sufficient rejection. If the source changes we must obtain
    # size, lot, impact, risk, cost and delayed resale before simulating fills.
    need(passed == 0, "this evidence cannot price a new position")
    return dict(start_usd=BUDGET / 1_000_000, blocked=n, qualified=0, trades=0,
                end_usd=BUDGET / 1_000_000, actual_net_usd=None)


def screen(items, outcomes):
    wallet = ledger(len(items), sum(x.risks and x.route for x in items))
    complete = [x for x in items if x.mature]
    priced = [x for x in complete if outcomes[x.key] is not None]
    marked = [outcomes[x.key] for x in priced]
    raw_seen = sum(outcomes[x.key] is not None for x in items)
    positive = sum(r > 1 for r in marked)
    # The first entry is selected independently of whether a later price exists.
    first = {}
    for x in complete:
        first.setdefault(x.coin, x)
    first_ratios = [outcomes[x.key] for x in first.values() if outcomes[x.key] is not None]
    return dict(starts=len(items), tokens=len({x.coin for x in items}),
                two_way_reference=sum(x.route for x in items), both_risks=sum(x.risks for x in items),
                observed_before_cut=raw_seen, missing_before_cut=len(items)-raw_seen,
                tail=len(items)-len(complete), tail_seen=raw_seen-len(marked),
                eligible=len(complete), observed=len(marked), missing=len(complete)-len(marked),
                observed_tokens=len({x.coin for x in priced}), gross_positive=positive,
                gross_bounds_pct=pct_bounds(positive, len(complete)-len(marked), len(complete)),
                median_gross_pct=rounded((median(marked)-1)*100) if marked else None,
                first_token=dict(eligible=len(first), observed=len(first_ratios),
                                 positive=sum(r > 1 for r in first_ratios),
                                 reuse_positive=sum(net_cash_micro(r) > 0 for r in first_ratios)),
                isolated_mark_cases={name: cash_case(marked, len(complete), held, stress)
                                     for name, held, stress in PROFILES}, wallet=wallet)


def ballot_study(data):
    results = []
    for w, pair in zip(data["windows"], data["paired"], strict=True):
        tag = w["name"]
        stats = w["stats"]
        total = stats["whole"]["reviews"]
        need((w["begin"], w["end"]) == (pair["start"], pair["end"]), "paired clocks")
        need(w["issues"]["candidate_records"] - w["issues"].get("duplicate", 0) == total, "duplicates")
        routes = {r["group"]: r for r in data["routes"] if r["block"] == tag}
        need(int(routes["all"]["total"]) == total, "route total")
        for r in routes.values():
            need(sum(int(r[k]) for k in ("skipped", "impact", "cost", "unsupported", "unknown", "clear"))
                 == int(r["total"]), "route split")
        gate = int(routes["all"]["clear"])
        masks = {int(k): n for k, n in stats["signature"].items()}
        need(sum(masks.values()) == stats["whole"]["through_holder"], "mask count")
        need(all(0 <= m <= 15 and n > 0 for m, n in masks.items()), "signature")
        counts = {name: sum(n for m, n in masks.items() if m & bits == bits)
                  for name, bits in MASKS.items()}
        strict = {name: ledger(n, gate) for name, n in counts.items()}
        need(pair["input_status"]["considered"] - pair["input_status"].get("duplicate", 0)
             == pair["observed"] == sum(v["n"] for v in pair["counts"].values()), "paired population")
        need(pair["spacing"]["conflicts"] == 0, "conflicting endpoint")
        samples = {}
        for key in PAIRS:
            q, ref = pair["followup"]["all"][key], pair["counts"][key]
            n, seen, miss = q["sample"], q["covered"], q["missing"]
            need(n == seen + miss and 0 <= q["over_hurdle"] <= q["rising"] <= seen <= ref["n"], "paired")
            need(ref["risk_clear"] == pair["followup"]["risk_clear"][key]["sample"] == 0,
                 "paired risk")
            samples[key] = dict(reviews=ref["n"], starts=n, observed=seen, missing=miss,
                                rising=q["rising"], over_hurdle=q["over_hurdle"],
                                bounds_pct=pct_bounds(q["over_hurdle"], miss, n),
                                wallet=ledger(ref["n"], ref["risk_clear"]))
        need(sum(v["starts"] for v in samples.values()) + pair["spacing"]["too_close"]
             + pair["spacing"]["too_late"] == pair["observed"], "paired spacing")
        results.append(dict(block=tag, reviews=total, mints=stats["mints"], common=sum(masks.values()),
                            route_clear=gate, post_guard_counts=counts, post_guard_wallets=strict,
                            smart_volume_routes={k: int(v) for k, v in routes["smart_flow"].items()
                                                 if k not in ("block", "group")},
                            separately_spaced=dict(reviews=pair["observed"], excluded=pair["spacing"],
                                original_hurdle_pct=rounded(100 * pair["hurdle"]), signals=samples)))
    need(len(results) == 2 and data["windows"][0]["end"] == data["windows"][1]["begin"], "boundary")
    return results


def evaluate(data):
    raw = data["anchors"]
    a = read_anchors(raw)
    sets = selections(a)
    ratios = endpoints(a, raw)
    confirm_source(sets, ratios, data["summary"])
    return dict(extract_sha256=PIN, design_sha256=export.PLAN,
                costs=dict(principal_micro=P, opening_cap_micro=BUDGET // 10,
                           fees_micro=rounded(2 * FEE), deposit_micro=rounded(DEPOSIT, 8),
                           multiplier=str(FACTOR), profiles={name: conditions(d, s) for name, d, s in PROFILES}),
                earlier=dict(screen_rows=len(a), review_token_pairs=len({(x.cycle, x.coin) for x in a}),
                             tokens=len({x.coin for x in a}), start=START, last_public_review=STOP,
                             screens={f"{m}m_{k}": screen(v, ratios) for (m, k), v in sets.items()}),
                later=ballot_study(data))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--originals", action="store_true", help="Also reproject pinned published sources")
    p.add_argument("--write", action="store_true", help="Create the report if absent")
    args = p.parse_args()
    doc = evaluate(load(args.originals))
    result = (json.dumps(doc, indent=2, allow_nan=False) + "\n").encode()
    target = HERE / "report.json"
    if args.write and not target.exists():
        with target.open("xb") as f:
            f.write(result)
    need(target.read_bytes() == result, "saved report differs")
    print("Verified", doc["earlier"]["screen_rows"], "overlapping observations and",
          sum(x["reviews"] for x in doc["later"]), "reviews. No qualifying trades.")
