"""Post-score diagnosis of the original weekday shifts. It cannot select a clock."""
from collections import defaultdict, Counter
from datetime import date
from itertools import combinations
from pathlib import Path
from statistics import mean, median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from engine import (CAPITAL, DAY, NAMES, FEES, PERIOD, Case, require, days, review_dates, snapshot, signal, account)
from capacity import bound
from match import ensure_seals, load, rows
from study import BASE, sha, source, json_bytes, csv_bytes, persist, check_files, timestamp

SHIFTS = tuple(range(1, 7))
ALL = tuple(range(7))
INPUTS = ["TimingPlan.md", "timing.py", "match.py", "Results.json", "Match.json"]


def main_cases(name):
    for rec in rows(name):
        if rec["mode"] == "Steady" and not rec["excluded"]:
            yield rec, (rec["window"], rec["cost"], int(rec["weekday"]))


def family(window, cost, weekday, ticker=""):
    return window, cost, weekday, ticker


def run_omissions(tables):
    panel, _ = source()
    limits = {}
    scenarios = {}
    for r in rows("Summary"):
        if r["mode"] == "Steady":
            scenarios[family(r["window"], r["cost"], int(r["weekday"]), r["excluded"])] = int(r["net"])
    for w, (lo, hi) in PERIOD.items():
        for weekday in ALL:
            observations = {d: snapshot(panel, d) for d in review_dates(lo, hi, weekday)}
            schedule = {d: signal(info, "Steady") for d, info in observations.items()}
            limit, _ = bound(panel, w, schedule)
            limits[w, weekday] = limit["ceiling"]
            tables["ClockCapacity"].append(dict(weekday=weekday, **limit))
            if not weekday:
                original = next(r for r in rows("Capacity") if r["window"] == w)
                require(all(str(value) == original[k] for k, value in limit.items()), "Monday ceiling changed")
                continue
            for dropped in NAMES:
                schedule = {d: signal(info, "Steady", dropped) for d, info in observations.items()}
                for cost in FEES:
                    out = account(panel, Case(w, cost, "Steady", weekday, dropped), schedule)
                    result = out["Summary"][0]
                    scenarios[family(w, cost, weekday, dropped)] = result["net"]
                    tables["Reranks"].append({k: result[k] for k in
                        ("window", "cost", "weekday", "excluded", "sales", "net", "fees",
                         "rejected", "draw_pct", "without_sale", "without_asset")})
    require(len(scenarios) == 4 * 7 * 13 and len(tables["Reranks"]) == 288, "rerank coverage")
    return scenarios, limits


def read_paths():
    lots = defaultdict(list)
    positions = defaultdict(set)
    daily = defaultdict(list)
    for row, key in main_cases("Daily"):
        daily[key].append(row)
    for row, key in main_cases("Sales"):
        entry, exit_ = date.fromisoformat(row["entry"]), date.fromisoformat(row["exit"])
        last = exit_ - DAY if row["reason"] in ("gap", "trend") else exit_
        require(last >= entry, "invalid intraday exposure")
        lot = dict(start=entry, last=last, sale=exit_, weekday=key[2], ticker=row["ticker"],
                   sequence=int(row["sequence"]), net=int(row["net"]))
        lots[key].append(lot)
        for d in days(entry, last):
            pair = (str(d), row["ticker"])
            require(pair not in positions[key], "duplicate exposure")
            positions[key].add(pair)
    for row, key in main_cases("Summary"):
        require(len(lots[key]) == int(row["sales"]) and len(positions[key]) == int(row["lot_days"]) and
                len({d for d, t in positions[key]}) == int(row["held_days"]), "exposure reconstruction")
        require(sum(x["net"] for x in lots[key]) == int(row["net"]), "lot contribution")
    return lots, positions, daily


def overlap(tables, period, cost, exposures):
    for a, b in combinations(ALL, 2):
        first, second = exposures[period, cost, a], exposures[period, cost, b]
        common, union = first & second, first | second
        tables["Overlap"].append(dict(window=period, cost=cost, first=a, second=b, first_lot_days=len(first),
                                      second_lot_days=len(second), shared_lot_days=len(common),
                                      union_lot_days=len(union), common_pct_union=round(100*len(common)/len(union), 4),
                                      shared_calendar_days=len({d for d, t in common})))
    counts = Counter(pair for k in SHIFTS for pair in exposures[period, cost, k])
    n = sum(counts.values())
    repeated = sum(v for v in counts.values() if v > 1)
    return dict(shift_lot_days=n, distinct_ticker_dates=len(counts),
                lot_days_shared_with_another_shift=repeated, shared_percent=round(100*repeated/n, 4),
                dates_shared_by_all_six=sum(v == 6 for v in counts.values()))


def group_lots(lots):
    """Connected intervals for one coin. Consecutive days alone do not join groups."""
    groups = []
    for name in NAMES:
        last = None
        for lot in sorted((x for x in lots if x["ticker"] == name), key=lambda x: (x["start"], x["weekday"])):
            if last is None or lot["start"] > last:
                groups.append([lot])
                last = lot["last"]
            else:
                groups[-1].append(lot)
                last = max(last, lot["last"])
    return groups


def episodes(tables, period, cost, sold):
    shifts = [x for d in SHIFTS for x in sold[period, cost, d]]
    episodes = []
    for group in group_lots(shifts):
        distribution = {f"day{d}": sum(t["net"] for t in group if t["weekday"] == d) for d in SHIFTS}
        result = dict(window=period, cost=cost, ticker=group[0]["ticker"],
                      first_entry=str(min(t["start"] for t in group)), last_sale=str(max(t["sale"] for t in group)),
                      sets=len({t["weekday"] for t in group}), trades=len(group),
                      net_sum=sum(distribution.values()), **distribution)
        episodes.append(result)
    require(sum(r["net_sum"] for r in episodes) == sum(r["net"] for r in shifts), "overlap groups")
    tables["Episodes"].extend(episodes)
    return max(episodes, key=lambda row: row["net_sum"])


def stats(values):
    return dict(mean=round(mean(values), 3), median=median(values), minimum=min(values), maximum=max(values),
                positive=sum(x > 0 for x in values), count=len(values))


def investigate(tables):
    nets, limits = run_omissions(tables)
    lots, exposure, daily = read_paths()
    summaries = {k: r for r, k in main_cases("Summary")}
    raw = {(r["window"], r["cost"], int(r["weekday"])): int(r["net"])
           for r in rows("Summary") if r["mode"] == "Raw"}
    by_name = {(*k, r["ticker"]): int(r["net"]) for r, k in main_cases("Assets")}
    overall = []
    for w in PERIOD:
        for cost in FEES:
            combined = episodes(tables, w, cost, lots)
            shared = overlap(tables, w, cost, exposure)
            names = []
            monday = nets[w, cost, 0, ""]
            for name in NAMES:
                contributed = [by_name[w, cost, k, name] for k in SHIFTS]
                frozen = [nets[w, cost, k, ""] - by_name[w, cost, k, name] for k in SHIFTS]
                reranked = [nets[w, cost, k, name] for k in SHIFTS]
                monday_subtract = monday - by_name[w, cost, 0, name]
                monday_rerank = nets[w, cost, 0, name]
                names.append(dict(window=w, cost=cost, ticker=name,
                                  monday_contribution=by_name[w, cost, 0, name],
                                  mean_shift_contribution=round(mean(contributed), 3),
                                  total_shift_contribution=sum(contributed),
                                  monday_without=monday_subtract, monday_rerank=monday_rerank,
                                  mean_fixed_without=round(mean(frozen), 3),
                                  mean_fixed_vs_monday=round(mean(frozen)-monday_subtract, 3),
                                  positive_fixed=sum(x > 0 for x in frozen),
                                  mean_rerank_without=round(mean(reranked), 3),
                                  mean_rerank_vs_monday=round(mean(reranked)-monday_rerank, 3),
                                  positive_rerank=sum(x > 0 for x in reranked)))
            tables["ByNameTiming"].extend(names)
            dominant = max(names, key=lambda r: r["total_shift_contribution"])
            asset = dominant["ticker"]
            clocks = []
            for day in ALL:
                key = (w, cost, day)
                row = summaries[key]
                own_best = row["top_asset"]
                sale = max(lots[key], key=lambda x: x["net"])
                require(sale["net"] == int(row["best_sale"]), "largest sale")
                net = int(row["net"])
                require(int(row["sales"]) <= limits[w, day], "capacity exceeded")
                marks = daily[key]
                high = max(marks, key=lambda r: int(r["equity"]))
                booked = max(marks, key=lambda r: int(r["settled"]))
                free = max(marks, key=lambda r: int(r["cash"]))
                omitted = [nets[w, cost, day, n] for n in NAMES]
                clocks.append(dict(window=w, cost=cost, weekday=day, net=net,
                                   raw=raw[key], vs_raw=net-raw[key], sales=int(row["sales"]),
                                   ceiling=limits[w, day], main_delta=net-monday,
                                   gross=int(row["gross"]), fees=int(row["fees"]), draw_pct=row["draw_pct"],
                                   top_sale_name=sale["ticker"], buy_date=str(sale["start"]),
                                   sale_date=str(sale["sale"]), sale_gain=sale["net"],
                                   without_sale=int(row["without_sale"]), top_asset=own_best,
                                   without_asset=int(row["without_asset"]),
                                   without_own_best_rerank=nets[w, cost, day, own_best],
                                   without_year=int(row["without_year"]), same_asset=asset,
                                   without_same_asset=net-by_name[w, cost, day, asset],
                                   rerank_without_same=nets[w, cost, day, asset],
                                   reranks_positive=sum(x > 0 for x in omitted),
                                   smallest_rerank=min(omitted),
                                   without_episode=net-combined[f"day{day}"] if day else "",
                                   peak_mark=int(high["equity"]), mark_date=high["date"],
                                   settled_on_peak=int(high["settled"]), cash_on_peak=int(high["cash"]),
                                   peak_settled=max(CAPITAL, int(booked["settled"])), settled_date=booked["date"],
                                   peak_free=max(CAPITAL, int(free["cash"])), free_date=free["date"]))
            tables["ClockDetail"].extend(clocks)
            overview = dict(window=w, cost=cost, fixed_monday_net=monday, strongest_shift_coin=dominant,
                            strongest_shift_episode=combined, shared_exposure=shared)
            for group, records in (("six", clocks[1:]), ("seven", clocks)):
                metrics = ["net", "raw", "vs_raw", "without_sale", "without_asset", "without_own_best_rerank",
                           "without_year", "without_same_asset", "rerank_without_same", "smallest_rerank", "sales"]
                if group == "six":
                    metrics.extend(("without_episode", "main_delta"))
                overview[group] = {field: stats([r[field] for r in records]) for field in metrics}
            overall.append(overview)
    return dict(purpose="Post-score description of overlapping clocks, amounts in millionths. No portfolio averaging.",
                shifts_only=6, all_starts=7, added_omissions=288, windows=overall)


def main(mode):
    require(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.dont_write_bytecode
            and sys.flags.no_site and mode in ("freeze", "run", "check"), "flags or mode")
    ensure_seals()
    if mode == "freeze":
        frozen = dict(post_score_utc=timestamp(), sha256={f: sha(BASE / f) for f in INPUTS})
        print(persist("TimingSeal.json", json_bytes(frozen), mode))
        return
    seal = load(BASE / "TimingSeal.json")
    check_files(BASE, seal["sha256"])
    results = defaultdict(list)
    report = investigate(results)
    files = {name+".csv": persist(name+".csv", csv_bytes(records), mode) for name, records in results.items()}
    files["TimingOverview.json"] = persist("TimingOverview.json", json_bytes(report), mode)
    receipt = dict(files=files, timing_seal=sha(BASE / "TimingSeal.json"),
                   rows={name: len(group) for name, group in results.items()})
    print("Post-score timing diagnostics", persist("TimingResults.json", json_bytes(receipt), mode))


if __name__ == "__main__":
    main(sys.argv[1])
