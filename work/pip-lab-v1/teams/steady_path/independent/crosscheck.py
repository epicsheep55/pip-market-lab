"""Read both sealed ledgers only after both replays were frozen and run.

Independently construct opening cash movements, detailed holdings, clock-specific
comparisons, integer scales and opportunity paths from the second replay.
"""

import csv
import hashlib
import io
import json
import runpy
import statistics
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta, datetime, timezone
from fractions import Fraction as Q
from itertools import pairwise
from pathlib import Path

HERE = Path(__file__).resolve().parent
LEAD = HERE.parent
KEY = "window cost mode weekday excluded"
DAY = timedelta(days=1)
PRICE = 100_000_000
RECEIPTS = {
    "Results.json": "7499e73097f4d091a59758d0c08b1e7516378a4be369ea4f7efd42fd9a6f548b",
    "../Results.json": "607997973639b95e4142691e9f3079e4a2924259974889fec773c2cdaa016083",
    "ClockResults.json": "cec6151a95d087f1da7561e7cfe4d3b83a680dc83e2ea2aa6e4a5bb9426424e0",
}


def need(value, message):
    if not value:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_csv(name, folder=HERE):
    with (folder / name).open(encoding="utf-8-sig") as f:
        yield from csv.DictReader(f)


def audit_sources():
    need(sys.version_info[:2] == (3, 12), "Python 3.12 required")
    for name, expected in RECEIPTS.items():
        need(digest(HERE / name) == expected, name)
    lead = json.loads((LEAD / "Results.json").read_bytes())
    own = json.loads((HERE / "Results.json").read_bytes())["summary"]
    extra = json.loads((HERE / "ClockResults.json").read_bytes())["record"]
    for folder, files in [(LEAD, lead["files"]), (HERE, own["sha256"]), (HERE, extra["digests"])]:
        for file, expected in files.items():
            need(digest(folder / file) == expected, ("receipt", file))
    need(digest(HERE / "Seal.json") == own["seal_sha256"], "original code seal")
    seal = json.loads((HERE / "Seal.json").read_bytes())["scope"]
    need(digest(HERE / "reconstruct.py") == seal["code_sha256"], "original code")
    return runpy.run_path(str(HERE / "reconstruct.py"))


def key(row):
    return tuple(row[k] for k in KEY.split())


def trade_key(row):
    return row["entry"], row["ticker"]


def compare(filename, columns, records):
    """Exact multiset equality preserves duplicate rows and does not depend on file ordering."""
    fields = columns.split()

    def project(values):
        return "|".join(str(values[name]) for name in fields)

    unmatched = Counter(project(r) for r in read_csv(filename, LEAD))
    original, expected = unmatched.total(), 0
    for r in records:
        expected += 1
        unmatched[project(r)] -= 1
    extras = [(k, v) for k, v in unmatched.items() if v]
    return {
        "fields": fields, "lead_rows": original, "independent_rows": expected,
        "equal": not extras, "nonmatching_records": sum(abs(v) for _, v in extras),
        "first_differences_positive_is_lead": extras[:3],
    }


def scales(sales):
    for sale in sales:
        fixed = 6200 if sale["cost"] == "standard" else 12400
        yield dict(sale, entry_ticks=Q(sale["entry_price"]) * PRICE,
                   exit_ticks100=Q(sale["exit_price"]) * PRICE * 100,
                   costs=sale["fees"], fixed=fixed, required=fixed + 620000)


def detailed_totals(tickets, screens):
    for r in read_csv("Summary.csv"):
        a = key(r)
        own = list(tickets[a].values())
        history = [int(s["elapsed"]) for s in own]
        winner = max(own, key=lambda s: int(s["net"]), default=None)
        largest = winner and int(winner["net"]) > 0
        annual, units = Counter(), Counter()
        for sale in own:
            annual[sale["exit"][:4]] += int(sale["net"])
            units[sale["ticker"]] += int(sale["net"])

        def strongest(totals):
            return max((t for t, v in totals.items() if v > 0), key=totals.get, default="")

        # Flat cash has no drawdown. The lead labels that empty interval by the first date.
        first = {"early": "2020-01-01", "later": "2024-01-01"}[a[0]]
        flat = r["draw_top"] == r["draw_bottom"]
        yield dict(
            r, from_peak=first if flat else r["draw_peak_date"],
            trough=first if flat else r["draw_low_date"], recovery=r["recovered"],
            worst_dollars_micro=r["draw_micro"], best_sale=winner["net"] if largest else 0,
            best_sequence=winner["sequence"] if largest else "", top_asset=strongest(units),
            best_asset=units[strongest(units)], top_year=strongest(annual), best_year=annual[strongest(annual)],
            open_lots=0, stops=int(r["gap_stops"]) + int(r["low_stops"]), gaps=r["gap_stops"],
            on_entry_stops=r["entry_day_stops"], median_elapsed_days=statistics.median(history) if history else "",
            assets=r["unique_coins"], max_positions=r["max_open"], reviews=len(screens[a]),
            broad_reviews=sum(int(v["breadth"]) >= 6 for v in screens[a].values()),
            debits=int(r["credits"]) - int(r["net"]), short_of_100=r["still_needed"])


def reconstruct_movements(incoming, outgoing, screens, buys, reviews):
    active, prior = defaultdict(set), defaultdict(lambda: (8_000_000, 8_000_000))
    for daily in read_csv("Daily.csv"):
        a = key(daily)
        day = daily["date"]
        free, settled = prior[a]
        blocked = set()
        for sale in outgoing[a, day]:
            if sale["reason"] in ("gap", "trend", "rank"):
                active[a].remove(sale["ticker"])
                free += int(sale["credit"])
                settled += int(sale["net"])
                blocked.add(sale["ticker"])
        screen = screens[a].get(day)
        if screen:
            reviews.append(dict(screen, survivors=" ".join(sorted(active[a])),
                                blocked_today=" ".join(sorted(blocked))))
            order = screen["top3"].split()
        else:
            order = ["BTC", "ETH", "BNB"] if a[2] == "Hold" else []
        for s in sorted(incoming[a, day], key=lambda s: order.index(s["ticker"])):
            require = int(s["credit"]) - int(s["net"])
            need(s["ticker"] not in active[a] | blocked, "rebuy")
            need(10 * require <= settled and require <= min(free, 820000), "budget")
            free -= require
            active[a].add(s["ticker"])
            buys.append(dict(s, date=day, entry_ticks=Q(s["entry_price"]) * PRICE,
                             required=require, cash=free, settled=settled))
        if screen:
            need(set(screen["held"].split()) == active[a], "opening holdings")
        need(len(active[a]) <= 3, "capacity")
        for sale in outgoing[a, day]:
            if sale["reason"] in ("stop", "end"):
                active[a].remove(sale["ticker"])
                free += int(sale["credit"])
                settled += int(sale["net"])
        need(len(active[a]) == int(daily["positions"]), "closing holdings")
        need((free, settled) == (int(daily["cash"]), int(daily["settled"])), "daily cash")
        prior[a] = free, settled
        yield dict(daily, names=" ".join(sorted(active[a])))
    need(not any(active.values()), "unsettled lots")


def signals(bars):
    for row in read_csv("Features.csv"):
        d = date.fromisoformat(row["review"])
        if d.weekday():
            continue
        s = row["ticker"]
        p = [bars[s][d - i * DAY].close * PRICE for i in range(58, 1, -1)]
        margin = 56 * p[-1] - sum(p[1:])
        need((margin > 0) == bool(int(row["above"])), "trend sign")
        yield dict(row, window="early" if d.year < 2024 else "later",
                   from_close=row["first_close"], known_close=row["last_close"], c0=p[0],
                   c28=p[28], c56=p[56], above_margin=margin, gain=p[-1] - p[0],
                   squared_changes=sum((x - y) ** 2 for x, y in pairwise(p)),
                   steady=row["squared_score"], raw=row["ratio56"], keep=row["ratio28"])


def group_results(summaries, tickets):
    for row in read_csv("Contributions.csv"):
        a, t = key(row), row["ticker"]
        gross = sum(int(s["gross"]) for s in tickets[a].values() if s["ticker"] == t)
        yield dict(row, lot_days=row["exposure_days"], gross=gross, fees=gross - int(row["net"]),
                   others=int(summaries[a]["net"]) - int(row["net"]))


def yearly():
    balance = defaultdict(lambda: 8_000_000)
    for r in read_csv("SettlementYears.csv"):
        balance[key(r)] += int(r["marked_change"])
        yield dict(r, mark_change=r["marked_change"], end_equity=balance[key(r)])


def selection(tickets):
    for row in read_csv("ClockRows.csv"):
        w, c, d = row["window"], row["cost"], row["weekday"]
        a, b = tickets[w, c, "Steady", d, ""], tickets[w, c, "Raw", d, ""]
        shared = a.keys() & b.keys()
        need(all(a[k]["net"] == b[k]["net"] for k in shared), "overlapping tickets")
        common_net = sum(int(a[k]["net"]) for k in shared)
        yield dict(row, common=len(shared), common_net=common_net, steady_only=len(a) - len(shared),
                   raw_only=len(b) - len(shared), steady_only_net=int(row["net"]) - common_net,
                   raw_only_net=int(row["raw"]) - common_net, advantage=row["delta_raw"])


def shadow(tickets, base):
    terms = base["TERMS"]["stress"]
    for w in ("early", "later"):
        a, b = (tickets[w, cost, "Steady", "0", ""] for cost in ("standard", "stress"))
        matched = sum(terms.proceeds(Q(t["exit_price"]) / Q(t["entry_price"])) - terms.outlay
                      for t in a.values())
        std = sum(int(t["net"]) for t in a.values())
        stress = sum(int(t["net"]) for t in b.values())
        yield dict(window=w, standard_net=std, stress_on_standard_buys=matched,
                   fee_effect=matched - std, admission_effect=stress - matched,
                   funded_stress=stress, common_entries=len(a.keys() & b.keys()))


def opportunity_paths(base, bars, ceilings):
    lookup = defaultdict(dict)
    for row in read_csv("Features.csv"):
        day = date.fromisoformat(row["review"])
        if not day.weekday():
            lookup[day][row["ticker"]] = base["Metrics"](
                row["above"] == "1", row["positive"] == "1",
                Q(row["squared_score"]) if row["squared_score"] else None, Q(row["ratio56"]), Q(row["ratio28"]))
    selected = defaultdict(set)
    for row in read_csv("Opportunities.csv", LEAD):
        if row["selected"] == "1":
            selected[row["window"]].add((date.fromisoformat(row["entry"]), row["ticker"]))
    for w, (start, end) in base["WINDOWS"].items():
        route = {d: base["choose"](v, "Steady") for d, v in lookup.items() if start <= d <= end}
        need(len(selected[w]) == ceilings[w], "opportunity count")
        realized = base["tally"](bars, route, (w, "standard", "Steady", 0, ""), None, witness=selected[w])
        for d, rule in route.items():
            for t in rule.eligible:
                stop = bars[t][d].opening * Q(17, 20)
                sale, why = end, "end"
                for when in base["all_days"](d, end):
                    if when > d and bars[t][when].opening <= stop:
                        sale, why = when, "gap"
                        break
                    if when > d and when in route and t not in route[when].retain:
                        sale, why = when, "trend"
                        break
                    if bars[t][when].low <= stop:
                        sale, why = when, "stop"
                        break
                take = int((d, t) in selected[w])
                if take:
                    need(realized[d, t] == (sale, why), "witness release")
                yield dict(window=w, entry=d, ticker=t, exit=sale, reason=why, selected=take)


def crosscheck():
    base = audit_sources()
    bars, _ = base["validate_archive"]()
    summaries = {key(r): r for r in read_csv("Summary.csv")}
    sales = list(read_csv("Sales.csv"))
    incoming, outgoing = defaultdict(list), defaultdict(list)
    tickets, screens = defaultdict(dict), defaultdict(dict)
    for sale in sales:
        a = key(sale)
        incoming[a, sale["entry"]].append(sale)
        outgoing[a, sale["exit"]].append(sale)
        need(trade_key(sale) not in tickets[a], "duplicate start")
        tickets[a][trade_key(sale)] = sale
    for review in read_csv("Reviews.csv"):
        screens[key(review)][review["date"]] = review
    buys, reviews, comparisons = [], [], {}
    daily = reconstruct_movements(incoming, outgoing, screens, buys, reviews)
    limits = [dict(r, minimum_shortfall=max(0, 100 - int(r["ceiling"]))) for r in
              read_csv("ClockCapacity.csv") if r["weekday"] == "0"]
    ceilings = {r["window"]: int(r["ceiling"]) for r in limits}
    denials = (dict(r, limit=min(820000, int(r["cash"]), int(r["settled"]) // 10))
               for r in read_csv("Denials.csv"))
    specs = [
        ("Daily.csv", daily), ("Buys.csv", buys), ("Reviews.csv", reviews),
        ("Summary.csv", detailed_totals(tickets, screens)), ("Sales.csv", scales(sales)),
        ("Denials.csv", denials), ("Signals.csv", signals(bars)),
        ("Assets.csv", group_results(summaries, tickets)), ("Years.csv", yearly()),
        ("Selection.csv", selection(tickets)), ("CostEffect.csv", shadow(tickets, base)),
        ("Capacity.csv", limits), ("Opportunities.csv", opportunity_paths(base, bars, ceilings)),
    ]
    for name, rows in specs:
        with (LEAD / name).open() as f:
            cols = next(csv.reader(f))
        if name == "Capacity.csv":
            cols = [x for x in cols if x not in ("max_states", "transitions")]
        comparisons[name] = compare(name, " ".join(cols), rows)
    return {
        "scope": "Every lead CSV field except two implementation-specific dynamic program counters",
        "notes": [
            "Flat cash draw dates use the first date under the lead convention. Independent fields were empty.",
            "Independent rational prices converted exactly to lead scales of 1e8 and 1e10.",
            "The lead's chosen hindsight schedule was independently replayed, without funding."
        ],
        "receipts": RECEIPTS, "code_sha256": digest(Path(__file__)),
        "all_match": all(record["equal"] for record in comparisons.values()),
        "tables": comparisons,
    }


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "check"
    need(mode in {"check", "save"}, "use save or check")
    data = crosscheck()
    if mode == "save" and data["all_match"]:
        with (HERE / "Crosscheck.json").open("x", encoding="utf-8", newline="\n") as f:
            json.dump(dict(utc=datetime.now(timezone.utc).isoformat(timespec="seconds"), report=data),
                      f, indent=2, sort_keys=True)
            f.write("\n")
    if not data["all_match"]:
        print(json.dumps({n: r for n, r in data["tables"].items() if not r["equal"]}, indent=2))
        raise ValueError("ledger disagreement")
    need(json.loads((HERE / "Crosscheck.json").read_bytes())["report"] == data, "crosscheck mismatch")
    print("Matched", {n: r["lead_rows"] for n, r in data["tables"].items()})
