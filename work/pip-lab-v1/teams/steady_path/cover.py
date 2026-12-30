"""A second proof of the Monday count limits, using a covering argument.

No account economics or strategy selection. The proof uses the frozen set
of eligible starts and their deterministic sale dates. It does not need the
trading state search that generated the original maximum.
"""
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import NamedTuple
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from match import rows, OTHER, ensure_seals
from study import BASE, sha, persist, json_bytes, csv_bytes
from engine import require


class Entry(NamedTuple):
    ticker: str
    entry: str
    sale: str
    through: str
    reason: str
    selected: int


def individual_cover(chronological):
    """Place a same-ticker cut on the earliest uncovered sale date.

    Every alternative entry in this ticker begun by that date and still
    open (or just sold) on the day is incompatible with this one.
    Replacing a cut by the earliest uncovered end preserves all its matches.
    """
    last = {}
    cuts = []
    for r in chronological:
        if last.get(r.ticker, "") < r.entry:
            last[r.ticker] = r.sale
            cuts.append((r.ticker, r.sale))
    return tuple(cuts)


def find_cover(entries):
    """Try common holding dates as cuts that split the remaining timeline.

    A cost-three cut on review date D covers every interval occupied after
    opening sales and buys on D. Remaining intervals are entirely to the
    left or right. Fill gaps between cuts with single-name cuts costing one.
    Optimality of this search is unnecessary for validity. Any such cover
    supplies a count limit. A feasible schedule of equal size makes it exact.
    """
    best = {"": (0, ())}
    for cut in sorted({r.entry for r in entries}) + ["~"]:
        options = []
        for start, (cost, points) in best.items():
            local = individual_cover(r for r in entries if start < r.entry and r.through < cut)
            if cut == "~":
                options.append((cost + len(local), points + local))
            else:
                options.append((cost + len(local) + 3, points + local + (("*", cut),)))
        best[cut] = min(options)
    return best["~"]


def covered_by(item, symbol, cut):
    if symbol == "*":
        return item.entry <= cut <= item.through
    return item.ticker == symbol and item.entry <= cut <= item.sale


def inputs(window):
    for r in rows("Opportunities"):
        if r["window"] != window:
            continue
        sale = r["exit"]
        require(r["reason"] in ("stop", "end", "trend", "gap"), "sale phase")
        last = sale if r["reason"] in ("stop", "end") else str(date.fromisoformat(sale) - timedelta(days=1))
        require(r["entry"] <= last, "empty interval")
        yield Entry(r["ticker"], r["entry"], sale, last, r["reason"], int(r["selected"]))


def validate(entries, selected):
    """Directly check unique tickers through sale and occupied slots on entry days."""
    by_id = {(r.ticker, r.entry, r.sale, r.reason): r for r in entries}
    require(len(by_id) == len(entries) and len(set(selected)) == len(selected), "duplicate start")
    actual = [by_id[t] for t in selected]
    for d in {r.entry for r in entries}:
        live = [r.ticker for r in actual if r.entry <= d <= r.sale]
        require(len(live) == len(set(live)), "repeated ticker on buy day")
        require(sum(r.entry <= d <= r.through for r in actual) <= 3, "four simultaneous lots")
    return actual


def prove():
    ensure_seals()
    group_rows, assignment, statistics = [], [], []
    for window in ("early", "later"):
        eligible = sorted(inputs(window), key=lambda r: r.sale)
        separable = individual_cover(eligible)
        bound, points = find_cover(eligible)
        types = Counter(s for s, d in points)
        global_count = types["*"]
        singles = len(points) - global_count
        require(global_count * 3 + singles == bound, "cover sum")
        lead = validate(eligible, [(r.ticker, r.entry, r.sale, r.reason) for r in eligible if r.selected])
        other = validate(eligible, [(r["coin"], r["buy"], r["sell"], r["reason"])
                                    for r in rows("Witness", OTHER) if r["window"] == window])
        require(bound == len(lead) == len(other), "upper and lower bounds differ")
        grouped = defaultdict(list)
        for option in eligible:
            # Assignment to just the first applicable group makes the sets
            # disjoint even where more than one cut covers a long position.
            k = next(i for i, (symbol, day) in enumerate(points) if covered_by(option, symbol, day))
            grouped[k].append(option)
        require(sum(map(len, grouped.values())) == len(eligible), "unassigned candidate")
        for i, (symbol, cut) in enumerate(points):
            group = grouped[i]
            limit = 3 if symbol == "*" else 1
            require(all(covered_by(r, symbol, cut) for r in group), "invalid certificate")
            require(sum(r in lead for r in group) == sum(r in other for r in group) == limit,
                    "witness failed to attain group limit")
            group_rows.append(dict(window=window, group=i+1, cut=cut, symbol=symbol, capacity=limit,
                                   candidates=len(group), earliest_entry=min(r.entry for r in group),
                                   last_exit=max(r.sale for r in group), chosen_lead=sum(r in lead for r in group),
                                   chosen_reviewer=sum(r in other for r in group)))
            for r in group:
                assignment.append(dict(window=window, group=i+1, cut=cut, symbol=symbol, capacity=limit,
                                       ticker=r.ticker, entry=r.entry, exposure_through=r.through,
                                       exit=r.sale, reason=r.reason, chosen_lead=int(r in lead),
                                       chosen_reviewer=int(r in other)))
        statistics.append(dict(window=window, options=len(eligible), ticker_only_ceiling=len(separable),
                               capacity_three_groups=global_count, capacity_one_groups=singles,
                               ceiling=bound, lead_witness=len(lead), second_witness=len(other)))
    return group_rows, assignment, statistics


if __name__ == "__main__":
    mode = sys.argv[1]
    require(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site and
            sys.dont_write_bytecode and mode in ("run", "check"), "Python or mode")
    groups, detail, totals = prove()
    stored = {f: persist(f, csv_bytes(table), mode) for f, table in
              [("CoverGroups.csv", groups), ("Coverage.csv", detail)]}
    proof = dict(summary=totals, files=stored, method=sha(BASE / "cover.py"),
                 scope="Explanatory upper bounds after scoring the unchanged Monday opportunity sets.")
    print(persist("Cover.json", json_bytes(proof), mode), totals)
