"""Independent verification of corrected peak labels, timing overlaps and shared episodes."""
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from itertools import combinations
from pathlib import Path
from statistics import mean, median

ROOT = Path(__file__).resolve().parent
LEAD = ROOT.parent
DAY = timedelta(days=1)
REF = "e2a480169605b75c51475b30ba52976070e856fa0fa8520a68b8d8ab05dae28f"


def need(ok, info):
    if not ok:
        raise ValueError(info)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rows(name, folder=LEAD):
    with (folder / name).open() as f:
        yield from csv.DictReader(f)


def ident(row):
    return row["window"], row["cost"], int(row["weekday"])


def selected(name):
    data = defaultdict(list)
    for r in rows(name, ROOT):
        if r["mode"] == "Steady" and not r["excluded"]:
            data[ident(r)].append(r)
    return data


def verify_peaks(sales):
    daily = selected("Daily.csv")
    peaks = {(ident(r), r["field"]): r for r in rows("PeakAudit.csv")}
    corrected = {ident(r): r for r in rows("ClockDetailChecked.csv")}
    original = {ident(r): r for r in rows("ClockDetail.csv")}
    need(len(peaks) == 84 and len(corrected) == len(original) == len(daily) == 28, "peak coverage")
    changed = []
    for key, days in daily.items():
        for measure, amount, when in (("cash", "peak_free", "free_date"),
                                      ("settled", "peak_settled", "settled_date"),
                                      ("equity", "peak_mark", "mark_date")):
            best = max(days, key=lambda x: int(x[measure]))
            closing = int(best[measure])
            label = "initial" if closing < 8_000_000 else best["date"]
            listed = peaks[key, measure]
            need((listed["daily_maximum"], listed["daily_date"]) == (best[measure], best["date"]), key)
            need(int(listed["maximum_including_opening_balance"]) == max(8_000_000, closing)
                 == int(corrected[key][amount]), ("peak", key))
            need(listed["peak_label"] == label == corrected[key][when], ("peak label", key))
            if measure == "equity":
                need(corrected[key]["cash_on_peak"] == best["cash"] and
                     corrected[key]["settled_on_peak"] == best["settled"], "mark components")
            else:
                sale = max(sales[key], key=lambda x: int(x[measure]))
                need(tuple(listed[k] for k in ("highest_after_a_sale", "sale_date", "sale_sequence")) ==
                     (sale[measure], sale["exit"], sale["sequence"]), ("immediate after sale", key))
        for col, val in corrected[key].items():
            if original[key][col] != val:
                changed.append([*key, col, original[key][col], val])
    need(changed == [["later", "stress", 0, "free_date", "2024-05-20", "initial"]], "unexpected revisions")
    return dict(daily_maxima=len(peaks), after_sale_maxima=56, labels_changed=changed,
                monday_later_stress_cash=peaks[("later", "stress", 0), "cash"])


def dates(s):
    start, end = date.fromisoformat(s["entry"]), date.fromisoformat(s["exit"])
    last = (end - start).days + int(s["reason"] in {"stop", "end"})
    return {(s["ticker"], start + DAY * i) for i in range(last)}


def components(sales):
    """Breadth-first search on edges where the same coin was held on a common UTC date."""
    lots = [(i, s, dates(s)) for i in range(1, 7) for s in sales[i]]
    todo = set(range(len(lots)))
    while todo:
        stack = [todo.pop()]
        cluster = []
        while stack:
            j = stack.pop()
            cluster.append(lots[j])
            linked = {k for k in todo if lots[j][2] & lots[k][2]}
            stack.extend(linked)
            todo.difference_update(linked)
        by_clock = Counter()
        for i, row, _ in cluster:
            by_clock[i] += int(row["net"])
        yield (cluster[0][1]["ticker"], min(s["entry"] for _, s, _ in cluster),
               max(s["exit"] for _, s, _ in cluster), len(by_clock), len(cluster),
               by_clock.total(), *(by_clock[i] for i in range(1, 7)))


def stats(v):
    return dict(count=len(v), positive=sum(n > 0 for n in v), minimum=min(v),
                maximum=max(v), median=median(v), mean=round(mean(v), 3))


def verify_timing(sales):
    result = []
    observed = json.loads((LEAD / "TimingOverviewChecked.json").read_bytes())["windows"]
    episodes = list(rows("Episodes.csv"))
    pairs = list(rows("Overlap.csv"))
    detail = {ident(r): r for r in rows("ClockDetailChecked.csv")}
    other = {ident(r): r for r in rows("ClockRows.csv", ROOT)}
    count = 0
    for summary in observed:
        w, c = summary["window"], summary["cost"]
        by_week = [sales[w, c, i] for i in range(7)]
        held = [set().union(*(dates(s) for s in group)) for group in by_week]
        for a, b in combinations(range(7), 2):
            common, all_pairs = held[a] & held[b], held[a] | held[b]
            matches = [r for r in pairs if (r["window"], r["cost"], int(r["first"]), int(r["second"])) ==
                       (w, c, a, b)]
            need(len(matches) == 1, "overlap coverage")
            fields = "first_lot_days second_lot_days shared_lot_days union_lot_days shared_calendar_days".split()
            need([int(matches[0][field]) for field in fields] == [
                len(held[a]), len(held[b]), len(common), len(all_pairs), len({d for _, d in common})], "pair")
            need(float(matches[0]["common_pct_union"]) == round(100 * len(common) / len(all_pairs), 4),
                 "pair fraction")
        totals = Counter(pair for seq in held[1:] for pair in seq)
        shared = sum(v for v in totals.values() if v >= 2)
        same = set.intersection(*held[1:])
        active = set.intersection(*({d for _, d in entries} for entries in held[1:]))
        check = dict(distinct_ticker_dates=len(totals), lot_days_shared_with_another_shift=shared,
                     shared_percent=round(100 * shared / totals.total(), 4), shift_lot_days=totals.total(),
                     ticker_dates_shared_by_all_six=len(same), utc_dates_with_all_six_active=len(active),
                     utc_dates_with_same_coin_on_all_six=len({d for _, d in same}))
        need(check == summary["shared_exposure"], "exposure labels")
        clusters = list(components(by_week))
        expected = [(r["ticker"], r["first_entry"], r["last_sale"], int(r["sets"]), int(r["trades"]),
                     int(r["net_sum"]), *(int(r[f"day{i}"]) for i in range(1, 7))) for r in episodes
                    if (r["window"], r["cost"]) == (w, c)]
        need(sorted(clusters) == sorted(expected), ("overlapping trades", w, c))
        best = max(clusters, key=lambda x: x[5])
        count += len(clusters)
        values = []
        for i in range(7):
            r, audit = detail[w, c, i], other[w, c, i]
            for k in "net raw without_sale without_asset without_year sales ceiling".split():
                need(r[k] == audit[k], (k, w, c, i))
            need(r["vs_raw"] == audit["delta_raw"] and r["smallest_rerank"] == audit["lowest_net"]
                 and r["reranks_positive"] == audit["positive_omissions"], ("clock contrasts", w, c, i))
            if i:
                after = int(audit["net"]) - best[5 + i]
                need(int(r["without_episode"]) == after, "episode subtraction")
                values.append(after)
        for field in ("net", "raw", "without_sale", "without_asset", "without_year", "sales", "vs_raw"):
            all_seven = [int(detail[w, c, i][field]) for i in range(7)]
            need(stats(all_seven) == summary["seven"][field] and
                 stats(all_seven[1:]) == summary["six"][field], ("summaries", field))
        need(stats(values) == summary["six"]["without_episode"], "episode summary")
        result.append(dict(window=w, cost=c, exposure=check, episodes=len(clusters),
                           largest_trade_group=best, without_largest_episode=stats(values)))
    need(count == len(episodes) == 290 and len(pairs) == 84, "totals")
    return result


def main():
    need(sys.version_info[:2] == (3, 12), "Python 3.12 required")
    corrections = json.loads((LEAD / "TimingCorrections.json").read_bytes())
    need(sha(LEAD / "TimingCorrections.json") == REF and
         sha(LEAD / "TimingResults.json") == corrections["source"], "timing receipt")
    for file in ("TimingResults.json", "TimingCorrections.json"):
        for name, ref in json.loads((LEAD / file).read_bytes())["files"].items():
            need(sha(LEAD / name) == ref, name)
    own = json.loads((ROOT / "Results.json").read_bytes())["summary"]["sha256"]
    own.update(json.loads((ROOT / "ClockResults.json").read_bytes())["record"]["digests"])
    for name in ("Daily.csv", "Sales.csv", "ClockRows.csv"):
        need(sha(ROOT / name) == own[name], name)
    sales = selected("Sales.csv")
    return dict(corrections_sha256=REF, checker=sha(Path(__file__)), peaks=verify_peaks(sales),
                timing=verify_timing(sales), pairs=84, trade_groups=290)


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "check"
    need(mode in {"save", "check"}, "save or check")
    result = main()
    path = ROOT / "TimingCheck.json"
    if mode == "save":
        with path.open("x", encoding="utf-8", newline="\n") as f:
            json.dump(result, f, indent=2)
            f.write("\n")
    need(json.dumps(json.loads(path.read_bytes()), sort_keys=True) == json.dumps(result, sort_keys=True), "saved data")
    print("Verified 84 daily and 56 after-sale maxima, 84 exposure pairs and 290 connected trade groups.")
