"""Additional descriptive calculations after both PIP-212 replays were sealed."""

import csv
import hashlib
import io
import json
import runpy
import statistics
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timezone, timedelta
from fractions import Fraction
from pathlib import Path

DIR = Path(__file__).resolve().parent
DAY = timedelta(days=1)
BASE_DIGESTS = {
    "Results.json": "7499e73097f4d091a59758d0c08b1e7516378a4be369ea4f7efd42fd9a6f548b",
    "reconstruct.py": "d5b5881f41cb0f5516bee93ac2f8576568fb11bef667d6b73082e8506ab34595",
    "../Results.json": "607997973639b95e4142691e9f3079e4a2924259974889fec773c2cdaa016083",
}


def sha(content):
    return hashlib.sha256(content).hexdigest()


def verify(condition, info):
    if not condition:
        raise ValueError(info)


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True, default=str) + "\n").encode()


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def write_once(path, data):
    with (DIR / path).open("xb") as f:
        f.write(data)


def get_rows(file):
    with (DIR / file).open(encoding="utf-8") as f:
        yield from csv.DictReader(f)


def csv_bytes(rows):
    target = io.StringIO()
    writer = csv.DictWriter(target, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return target.getvalue().encode()


def verify_inputs():
    verify(sys.version_info[:2] == (3, 12), "Python 3.12 required")
    for file, digest in BASE_DIGESTS.items():
        verify(sha((DIR / file).read_bytes()) == digest, ("original receipt mismatch", file))
    prior = json.loads((DIR / "Results.json").read_bytes())["summary"]
    for file, digest in prior["sha256"].items():
        verify(sha((DIR / file).read_bytes()) == digest, ("original data mismatch", file))
    return BASE_DIGESTS | {f: sha((DIR / f).read_bytes()) for f in ("weekday_check.py", "Followup.md")}


def restore_features(base):
    factors = defaultdict(dict)
    for row in get_rows("Features.csv"):
        d, ticker = date.fromisoformat(row["review"]), row["ticker"]
        verify(ticker not in factors[d] and date.fromisoformat(row["last_close"]) == d - DAY * 2,
               ("duplicate or future factor", d, ticker))
        factors[d][ticker] = base["Metrics"](
            row["above"] == "1", row["positive"] == "1",
            Fraction(row["squared_score"]) if row["squared_score"] else None,
            Fraction(row["ratio56"]), Fraction(row["ratio28"]))
    verify(all(set(row) == set(base["COINS"]) for row in factors.values()), "universe")
    return factors


class SummaryOnly:
    """All account events still processed by the locked implementation."""
    def __init__(self, headings):
        self.headings = headings
        self.summary = None
        self.counts = Counter()

    def add(self, source, *values):
        self.counts[source] += 1
        if source == "Summary.csv":
            self.summary = dict(zip(self.headings, values, strict=True))


def single_name_upper_bound(road, bars, last, witness):
    """Ignore the shared three slots. A name may never overlap itself or re-buy on its sale date.

    For one name the earliest sale can replace any other first sale without excluding a later
    start. Repeat that exchange on the remaining suffix. The sum over names is an upper bound.
    This path computes each opportunity's end independently of the main dynamic program.
    """
    opportunities = {}
    by_symbol = defaultdict(list)
    for d, flag in road.items():
        for sym in flag.eligible:
            low_check = 17 * bars[sym][d].opening
            events = [(last, 3, "end")]
            for i in range((last - d).days + 1):
                j = d + DAY * i
                q = bars[sym][j]
                if i and 20 * q.opening <= low_check:
                    events.append((j, 0, "gap"))
                if i and j in road and sym not in road[j].retain:
                    events.append((j, 1, "trend"))
                if 20 * q.low <= low_check:
                    events.append((j, 2, "stop"))
                if len(events) > 1:
                    break
            sale, phase, reason = min(events)
            by_symbol[sym].append((sale, d))
            opportunities[d, sym] = sale, phase, reason
    stack = []
    last_sale = {}
    for r in witness:
        d, sym = date.fromisoformat(r["buy"]), r["coin"]
        sale, phase, reason = opportunities[d, sym]
        verify(str(sale) == r["sell"] and reason == r["reason"], ("witness exit", r))
        verify(last_sale.get(sym, date.min) < d, ("duplicate or same-day reentry", r))
        last_sale[sym] = sale
        stack = [(t, e, p) for t, e, p in stack if e > d or (e == d and p >= 2)]
        stack.append((sym, sale, phase))
        verify(len(stack) <= 3, ("no slot", r))
    count = 0
    for contracts in by_symbol.values():
        prior_sale = date.min
        for sale, buy in sorted(contracts):
            if buy > prior_sale:
                count += 1
                prior_sale = sale
    return count


def extra(base):
    bars, _ = base["validate_archive"]()
    factors = restore_features(base)
    old = {(row["window"], row["cost"], row["mode"], int(row["weekday"]), row["excluded"]): row
           for row in get_rows("Summary.csv")}
    capacities, witnesses, omitted, clocks = [], [], [], []
    overview = {}
    days = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
    for window, (first, last) in base["WINDOWS"].items():
        for weekday in range(7):
            schedule = [d for d in base["all_days"](first, last - DAY * 6) if d.weekday() == weekday]
            road = {d: base["choose"](factors[d], "Steady") for d in schedule}
            helper = base["Tables"]()
            max_sales = base["hindsight_capacity"](window, road, bars, helper)
            chosen = list(helper.read("Witness.csv"))
            check = single_name_upper_bound(road, bars, last, chosen)
            verify(len(chosen) == max_sales <= check, "calendar upper bound")
            opportunities = sum(len(r.eligible) for r in road.values())
            capacities.append(dict(window=window, weekday=weekday, ceiling=max_sales,
                                   symbols_only_bound=check, reviews=len(road),
                                   breadth_pass=sum(s.breadth >= 6 for s in road.values()),
                                   opportunities=opportunities))
            witnesses.extend(dict(weekday=weekday, **r) for r in chosen)
            exclusions = defaultdict(dict)
            for skip in base["COINS"]:
                shifted = {d: base["choose"](factors[d], "Steady", skip) for d in schedule}
                for cost in base["TERMS"]:
                    key = (window, cost, "Steady", weekday, skip)
                    record = SummaryOnly(base["HEADERS"]["Summary.csv"].split())
                    base["tally"](bars, shifted, key, record)
                    result = record.summary
                    verify(result["sales"] == record.counts["Sales.csv"], "missing sale")
                    verify(record.counts["Reviews.csv"] == len(schedule), "missing review")
                    verify(record.counts["Daily.csv"] == (last - first).days + 1, "missing day")
                    exclusions[cost][skip] = result["net"]
                    if weekday:
                        omitted.append(dict(window=window, cost=cost, weekday=weekday, excluded=skip,
                                            sales=result["sales"], net=result["net"],
                                            denied=result["rejected"], missing=result["missing"]))
                    else:
                        verify(all(str(v if v is not None else "") == old[key][k]
                                   for k, v in result.items()), ("Monday control", key))
            for cost in base["TERMS"]:
                key = (window, cost, "Steady", weekday, "")
                actual = old[key]
                net = int(actual["net"])
                raw = int(old[window, cost, "Raw", weekday, ""]["net"])
                hold = int(old[window, cost, "Hold", 0, ""]["net"])
                names = exclusions[cost]
                verify(int(actual["sales"]) <= max_sales, "sales over capacity")
                clocks.append(dict(
                    window=window, cost=cost, weekday=weekday, name=days[weekday],
                    sales=int(actual["sales"]), ceiling=max_sales, net=net, raw=raw,
                    delta_raw=net - raw, hold=hold, delta_hold=net - hold,
                    without_sale=int(actual["without_sale"]), without_asset=int(actual["without_asset"]),
                    without_year=int(actual["without_year"]), draw_pct=actual["draw_pct"],
                    positive_omissions=sum(v > 0 for v in names.values()),
                    weakest_omission=min(names, key=names.get), lowest_net=min(names.values()),
                    highest_net=max(names.values())))
    verify(len(omitted) == 288 and len(clocks) == 28 and len(capacities) == 14, "scope")
    for window in base["WINDOWS"]:
        overview[window] = {}
        for cost in base["TERMS"]:
            group = [r for r in clocks if r["window"] == window and r["cost"] == cost]
            verify(len(group) == 7, "weekday coverage")
            stats = {}
            for field in ("net", "raw", "delta_raw", "delta_hold", "without_sale",
                          "without_asset", "without_year", "lowest_net"):
                v = [r[field] for r in group]
                stats[field] = {
                    "sum_for_mean_only": sum(v), "mean_micro_rounded": round(Fraction(sum(v), len(v))),
                    "median_micro": statistics.median(v), "strictly_positive": sum(i > 0 for i in v)}
            stats["largest_ceiling"] = max(r["ceiling"] for r in group)
            stats["fewest_sales"] = min(r["sales"] for r in group)
            stats["most_sales"] = max(r["sales"] for r in group)
            stats["clock_order_desc"] = [r["name"] for r in sorted(group, key=lambda r: -r["net"])]
            overview[window][cost] = stats
    return {"ClockCapacity.csv": csv_bytes(capacities), "ClockWitness.csv": csv_bytes(witnesses),
            "Reranks.csv": csv_bytes(omitted), "ClockRows.csv": csv_bytes(clocks),
            "ClockAudit.json": encode(overview)}


def main(mode):
    verify(mode in {"seal", "save", "check"}, "use seal, save or check")
    inputs = verify_inputs()
    if mode == "seal":
        write_once("ClockSeal.json", encode(dict(inputs=inputs, locked_utc=utc())))
        return
    locked = (DIR / "ClockSeal.json").read_bytes()
    verify(json.loads(locked)["inputs"] == inputs, "new challenge inputs")
    content = extra(runpy.run_path(str(DIR / "reconstruct.py")))
    hashes = {k: sha(v) for k, v in content.items()}
    record = {"seal": sha(locked), "digests": hashes}
    if mode == "save":
        for k, v in content.items():
            write_once(k, v)
        write_once("ClockResults.json", encode(dict(saved_utc=utc(), record=record)))
    verify(json.loads((DIR / "ClockResults.json").read_bytes())["record"] == record, "receipt")
    for k, v in content.items():
        verify((DIR / k).read_bytes() == v, ("replay", k))
    print("Weekday check", sha((DIR / "ClockResults.json").read_bytes()))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "check")
