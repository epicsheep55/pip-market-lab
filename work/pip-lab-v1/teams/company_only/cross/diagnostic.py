"""PIP-287. Local-only, hypothetical single-stock outcomes. Python 3.12 -B -I -S."""
import csv
import datetime as dt
import hashlib
import importlib.util
import io
import json
import math
import statistics
import sys
from collections import Counter
from pathlib import Path


HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
REFERENCE = LAB / "teams/company_universe"
SEAL = HERE / "Seal.json"
ORIGIN = "5c43dc8e65ed1e9ee4a6d6e786c5cd01be800ff21968b2722316f0eb7e67bc65"
PLAN = "170ad2f7b69dfd5d30fda590c271bd808c3e71e01c7e6595fb95706f0fc30d20"
COSTS = {"standard": .0005, "stress": .002}
CAPITAL = 40000.


def require(ok, why):
    if not ok:
        raise ValueError(why)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path):
    require(path.resolve() == path and path.is_relative_to(LAB), "source location")
    return path.read_bytes()


def write(path, data):
    require(path.resolve() == path and path.parent == HERE, "destination")
    if not path.exists():
        with path.open("xb") as out:
            out.write(data)
    require(read(path) == data, f"refuse changed result {path.name}")
    return digest(data)


def serialize(obj):
    return (json.dumps(obj, allow_nan=False, sort_keys=True, indent=2) + "\n").encode("ascii")


def table(rows):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode("ascii")


def check():
    require(digest(read(HERE.parent / "Plan.md")) == PLAN, "lead plan")
    reference = read(REFERENCE / "Seal.json")
    require(digest(reference) == ORIGIN, "prior seal")
    files = json.loads(reference)["files"]
    files["teams/company_universe/Seal.json"] = ORIGIN
    files["multi_asset/Adjusted.csv"] = "09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58"
    for path, expected in files.items():
        require(digest(read(LAB / path)) == expected, f"changed {path}")
    for path in [Path(__file__).resolve(), HERE.parent / "Plan.md", HERE / "Plan.md"]:
        files[path.relative_to(LAB).as_posix()] = digest(read(path))
    return files


def histories():
    spec = importlib.util.spec_from_file_location("prior", REFERENCE / "study.py")
    prior = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(prior)
    engine = prior.module("accounting", LAB / "multi_asset/engine.py")
    names, months, audit = prior.read_history(engine)
    require(months[13][0][0] == "2016-01-04" and months[-1][-1][0] == "2026-06-30", "dates")
    return names, months, audit


def rank(names, history):
    # Given only the prior 12 months, plus their preceding final session.
    require(len(history) == 13, "history width")
    first, start = history[0][-1]
    last, end = history[-1][-1]
    require(first[5:7] == last[5:7] and int(first[:4]) + 1 == int(last[:4]), "span")
    ready = set(names).intersection(start)
    for month in history[1:]:
        for _, quotes in month:
            ready.intersection_update(quotes)
    return sorted(ready, key=lambda ticker: (-end[ticker] / start[ticker], ticker))


def cash_if_sold(entry, exit_price, rate):
    # A fixed dollar order including the first $1 commission. Liquidate every unit.
    units = ((CAPITAL - 1.) / (1. + rate)) / entry
    gross = units * exit_price
    result = gross - (1. + rate * gross)
    require(math.isfinite(result) and result >= 0, "invalid liquidation")
    return result


def check_observed(block, available):
    for day, observed in block:
        absent = set(available) - observed.keys()
        require(not absent, f"unpriced holding {day} {sorted(absent)}")


def run_tests(names, months):
    history = months[0:13]
    ordered = rank(names, history)
    arbitrary = ordered[0]
    # Remove only an interior price. The two ranking endpoints remain intact.
    altered = [block[:] for block in history]
    day, obs = altered[4][2]
    altered[4][2] = (day, {s: p for s, p in obs.items() if s != arbitrary})
    require(rank(names, altered) == ordered[1:], "missing interior history admitted")
    day, obs = months[13][2]
    try:
        check_observed([(day, {s: p for s, p in obs.items() if s != arbitrary})], ordered)
    except ValueError as ex:
        require("unpriced holding" in str(ex), "fault check")
    else:
        raise ValueError("missing holding ignored")
    require(rank(names, history) == ordered, "prior ranking changed after future gap")
    for rate in COSTS.values():
        net = cash_if_sold(13., 13., rate)
        require(0 < net < CAPITAL and abs(net - (CAPITAL - 2.) + 2 * (CAPITAL - 1.) * rate / (1. + rate)) < 1.e-8,
                "flat-price round-trip charge")


def episodes(entries):
    # Runs of monthly winning starts, not a claim about independent positions.
    days = {}
    for start, ticker in entries:
        days.setdefault(ticker, []).append(int(start[:4])*12 + int(start[5:7]))
    lengths = []
    for months in days.values():
        previous = None
        for value in sorted(months):
            if previous is None or value != previous + 1:
                lengths.append(0)
            lengths[-1] += 1
            previous = value
    return len(lengths), max(lengths, default=0)


def most(counter):
    return min(counter, key=lambda s: (-counter[s], s)) if counter else ""


def observed(names, months):
    coverage = json.loads(read(LAB / "teams/historical_membership/Coverage.json"))
    blocks = []
    for i in range(13, len(months) - 11):
        history = months[i-13:i]
        since, prior = history[1][0]
        cutoff, through = history[-1][-1]
        entry, purchase = months[i][0]
        ordered = rank(names, history)
        require(since < cutoff < entry and len(ordered) >= 8, "prefix")
        omissions = sorted(set(names)-set(ordered))
        if entry[5:7] == "01":
            ref = coverage["january"][entry[:4]]
            require(ref["all_prior_sessions"] == len(ordered) and ref["missing_prior"] == omissions,
                    "prior coverage")
        for n in (12, 16):
            if i + n > len(months):
                continue
            end, sale = months[i+n-1][-1]
            paired = n == 12 and i + 24 <= len(months)
            if paired:
                second_entry, second_purchase = months[i+12][0]
                second_end, second_sale = months[i+23][-1]
                require(end < second_entry < second_end, "fresh pair separation")
            for block in months[i:i+(24 if paired else n)]:
                check_observed(block, ordered)
            for cost, rate in COSTS.items():
                results = {}
                for r, ticker in enumerate(ordered, start=1):
                    prior_cash = cash_if_sold(prior[ticker], through[ticker], rate)
                    cash = cash_if_sold(purchase[ticker], sale[ticker], rate)
                    next_cash = cash_if_sold(second_purchase[ticker], second_sale[ticker], rate) if paired else ""
                    results[ticker] = dict(cost=cost, start=entry[:7], months=n, ticker=ticker, rank=r,
                                           prior_cash=prior_cash, cash=cash, next_cash=next_cash)
                blocks.append((dict(cost=cost, start=entry[:7], months=n, prior_first=since, signal=cutoff,
                                    ranking_base=history[0][-1][0], entry=entry, end=end,
                                    next_entry=second_entry if paired else "", next_end=second_end if paired else "",
                                    missing_prior="+".join(omissions)), results))
    return blocks


def exclude_best(names, months):
    # Hindsight-only removal, never fed to the main eligibility test.
    complete = set(rank(names, months[:13]))
    for block in months[13:]:
        for _, observed in block:
            complete.intersection_update(observed)
    first = months[13][0][1]
    last = months[-1][-1][1]
    return sorted(complete, key=lambda s: (-last[s] / first[s], s))[:3]


def detail(header, results, group, omitted):
    pool = [t for t in results if t not in omitted]
    top = set(pool[:5])
    require(len(top) == 5 and len(pool) == len(results) - len(omitted), "exclusions")
    goal = CAPITAL + 4000. * header["months"]
    balances = {t: results[t]["cash"] for t in pool}
    hits = {t for t in pool if balances[t] >= goal}
    lost = {t for t in pool if balances[t] < CAPITAL}
    prev = {t for t in pool if results[t]["prior_cash"] >= 88000.}
    paired = set(pool) if header["next_entry"] else set()
    later = {t for t in paired if results[t]["next_cash"] >= 88000.}
    later_loss = {t for t in paired if results[t]["next_cash"] < CAPITAL}
    both = hits & later
    require(all(results[t]["next_cash"] != "" for t in paired), "pair completeness")
    least = min(pool, key=lambda t: (balances[t], t))
    best = min(pool, key=lambda t: (-balances[t], t))
    return (dict(group=group, **header, eligible=len(pool), hits=len(hits), losses=len(lost),
                 top_hits=len(top & hits), top_losses=len(top & lost), prior_hits=len(prev),
                 prior_hits_now_hit=len(prev & hits), prior_hits_now_loss=len(prev & lost),
                 paired=len(paired), paired_first_hits=len(paired & hits),
                 paired_second_hits=len(later), paired_both=len(both), top_paired_both=len(top & both),
                 paired_first_hits_next_loss=len(hits & later_loss), paired_second_losses=len(later_loss),
                 leaders="+".join(pool[:5]), successful_leaders="+".join(sorted(top & hits)),
                 winners="+".join(sorted(hits)), both_names="+".join(sorted(both)),
                 repeated_from_prior="+".join(sorted(prev & hits)), best_name=best, best_cash=balances[best],
                 worst_name=least, worst_cash=balances[least], median_cash=statistics.median(balances.values())),
            [results[t] for t in pool])


def aggregate(group, cost, months, sample, blocks):
    starts = [r for r, _ in blocks]
    rows = [i for _, values in blocks for i in values]
    leaders = [i for _, values in blocks for i in values[:5]]
    target = CAPITAL + 4000. * months
    totals = {field: sum(r[field] for r in starts) for field in (
        "eligible", "hits", "losses", "top_hits", "top_losses", "prior_hits", "prior_hits_now_hit",
        "prior_hits_now_loss", "paired", "paired_first_hits", "paired_second_hits", "paired_both",
        "top_paired_both", "paired_first_hits_next_loss", "paired_second_losses")}
    wins = [(i["start"], i["ticker"]) for i in rows if i["cash"] >= target]
    leaders_met = [(i["start"], i["ticker"]) for i in leaders if i["cash"] >= target]
    winner_count = Counter(t for _, t in wins)
    selected_count = Counter(t for _, t in leaders_met)
    successive = Counter(i["ticker"] for i in rows if i["cash"] >= target and i["next_cash"] != ""
                         and i["next_cash"] >= 88000.)
    runs, longest = episodes(wins)
    earlier_hits = [i for i in rows if i["prior_cash"] >= 88000.]
    followups = [i for i in rows if i["cash"] >= target and i["next_cash"] != ""]
    require(len(rows) == totals["eligible"] and len(wins) == totals["hits"] and
            len(leaders_met) == totals["top_hits"] and len(followups) == totals["paired_first_hits"] and
            len(earlier_hits) == totals["prior_hits"] and sum(successive.values()) == totals["paired_both"],
            "count reconciliation")
    require(all(0 <= r["hits"] <= r["eligible"] - r["losses"] for r in starts), "hit overlap")
    def extremes(items, key):
        ordered = sorted(items, key=lambda r: (r[key], r["ticker"], r["start"]))
        return (ordered[0][key], statistics.median(i[key] for i in items), ordered[-1][key],
                ordered[0]["ticker"] + " " + ordered[0]["start"],
                ordered[-1]["ticker"] + " " + ordered[-1]["start"]) if items else ("",) * 5
    lo, mid, hi, low, high = extremes(rows, "cash")
    tlo, tmid, thi, tlow, thigh = extremes(leaders, "cash")
    nlo, nmid, nhi, nlow, nhigh = extremes(followups, "next_cash")
    return dict(group=group, cost=cost, months=months, sample=sample, starts=len(blocks),
                selected=len(leaders), **totals, missed_hits=len(wins)-len(leaders_met),
                pair_starts=sum(r["paired"] > 0 for r in starts),
                distinct_eligible=len({r["ticker"] for r in rows}), distinct_winners=len(winner_count),
                distinct_selected=len({r["ticker"] for r in leaders}),
                distinct_top_hits=len(selected_count), distinct_both=len(successive),
                starts_with_hit=sum(r["hits"] > 0 for r in starts),
                starts_with_top_hit=sum(r["top_hits"] > 0 for r in starts),
                starts_with_both=sum(r["paired_both"] > 0 for r in starts),
                max_simultaneous=max(r["hits"] for r in starts),
                max_simultaneous_starts="+".join(r["start"] for r in starts if r["hits"] ==
                                               max(z["hits"] for z in starts)),
                winning_runs=runs, longest_winning_run=longest,
                most_wins_name=most(winner_count), most_wins=winner_count[most(winner_count)],
                most_top_hits_name=most(selected_count), most_top_hits=selected_count[most(selected_count)],
                min_cash=lo, median_cash=mid, max_cash=hi, low=low, high=high, top_min=tlo, top_median=tmid,
                top_max=thi, top_low=tlow, top_high=thigh, next_after_hit_min=nlo, next_after_hit_median=nmid,
                next_after_hit_max=nhi, low_pair=nlow, high_pair=nhigh)


def reconcile(blocks):
    lookup = {(hdr["cost"], hdr["start"]): values for hdr, values in blocks if hdr["months"] == 12}
    comparisons = 0
    for hdr, values in blocks:
        if not hdr["next_entry"]:
            continue
        second = lookup[hdr["cost"], hdr["next_entry"][:7]]
        for ticker, first in values.items():
            require(ticker in second and second[ticker]["cash"] == first["next_cash"] and
                    second[ticker]["prior_cash"] == first["cash"], "prior/next alignment")
            comparisons += 1
    return comparisons


def score(sha):
    require(digest(read(SEAL)) == sha and check() == json.loads(read(SEAL))["files"], "changed input")
    names, prices, audit = histories()
    run_tests(names, prices)
    blocks = observed(names, prices)
    require(len(blocks) == 2*(115+111), "window total")
    checked_pairs = reconcile(blocks)
    best = exclude_best(names, prices)
    omitted = {"all": [], "no_named": ["GOOGL", "NVDA"], "no_best": best}
    starts, summary = [], []
    samples = {
        "rolling": lambda r: True,
        "january": lambda r: r["start"].endswith("-01"),
        "early_first": lambda r: r["end"] < "2021",
        "late_first": lambda r: r["start"] >= "2021",
        "early_pair": lambda r: r["next_end"] and r["next_end"] < "2021",
        "late_pair": lambda r: r["next_end"] and r["start"] >= "2021",
        "first": lambda r: r["start"] == "2016-01",
    }
    for group, skip in omitted.items():
        for cost in COSTS:
            for n in (12, 16):
                group_blocks = [detail(h, series, group, skip) for h, series in blocks
                                if h["cost"] == cost and h["months"] == n]
                starts.extend(h for h, _ in group_blocks)
                for sample, keep in samples.items():
                    if n == 16 and sample.endswith("pair"):
                        continue
                    selected = [(h, records) for h, records in group_blocks if keep(h)]
                    row = aggregate(group, cost, n, sample, selected)
                    if sample in ("rolling", "january"):
                        expected = (115 if n == 12 else 111) if sample == "rolling" else 10
                        expected_pair = (103 if sample == "rolling" else 9) if n == 12 else 0
                        require(row["starts"] == expected and row["pair_starts"] == expected_pair, "cohort")
                    summary.append(row)
    require(check() == json.loads(read(SEAL))["files"], "inputs changed during scoring")
    outcomes = [row for _, values in blocks for row in values.values()]
    tables = {"Outcomes.csv": outcomes, "Starts.csv": starts, "Summary.csv": summary}
    evidence = dict(seal=sha, reader="DuckDB 1.4.4", sources=audit, excluded=omitted,
                    unpriced_after_entry=0, matched_paired_cash_and_prior_status=checked_pairs,
                    tests=["prior gap excluded", "future gap stopped", "unchanged causal rank",
                           "flat price after costs", "all January coverage matched", "consecutive years matched"],
                    counts={name: len(rows) for name, rows in tables.items()},
                    sha256={name: write(HERE / name, table(rows)) for name, rows in tables.items()})
    print("Evidence", write(HERE / "Evidence.json", serialize(evidence)), evidence["counts"])


if __name__ == "__main__":
    require(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site and
            sys.dont_write_bytecode and __debug__, "Python 3.12 -B -I -S")
    if sys.argv[1:] == ["seal"]:
        require(not SEAL.exists() and not any(HERE.glob("*.csv")), "already sealed")
        seal = dict(utc=dt.datetime.now(dt.timezone.utc).isoformat(), python=sys.version.split()[0], files=check())
        print(write(SEAL, serialize(seal)))
    elif len(sys.argv) == 3 and sys.argv[1] == "score":
        score(sys.argv[2])
    else:
        raise SystemExit("Use seal once or score plus SHA-256 of seal")
