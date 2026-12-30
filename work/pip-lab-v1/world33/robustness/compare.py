"""PIP-529. Matched univariate historical examples. No market access or new trades."""
import csv
from collections import defaultdict
from decimal import Decimal as D, getcontext
from functools import lru_cache
import hashlib
from io import StringIO
from itertools import combinations
import json
from math import comb
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
CROSS = LAB / "teams/company_only/cross"
PANEL = LAB / "multi_asset/Adjusted.csv"
RELEASE = "ca464d920c6f7684f1885376b118b017f34ee9572aa3ce454f1e2a5f48a4b8d0"
FROZEN = "c50ede0df6654c77338d07646e476f5070c21802688feebf922a539c9676172c"
PRICES = "09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58"
BASE = D(40000)
TARGET = D(88000)
RATES = {"standard": D("0.0005"), "stress": D("0.002")}
WIDTHS = ("1", "8", "32", "all")
NAMES = ("cash", "beat_cash", "beat_spy", "beat_qqq", "hit", "oracle", "oracle_hit", "agree", "spy", "qqq")
getcontext().prec = 80


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)


def mon(i):
    return f"{2016 + i//12}-{i%12+1:02d}"


def control(session, start, end, ticker, rate):
    entry, exit = (D(session[day][ticker]) for day in (start, end))
    assert entry.is_finite() and exit.is_finite() and min(entry, exit) > 0
    return (BASE - 1) / (1 + rate) * exit / entry * (1 - rate) - 1


def inputs():
    assert digest(HERE / "Scope.md") == FROZEN
    assert digest(PANEL) == PRICES and digest(CROSS / "Release.json") == RELEASE
    release = json.loads((CROSS / "Release.json").read_bytes())
    for name in ("Outcomes.csv", "Starts.csv", "Evidence.json", "Plan.md"):
        assert digest(CROSS / name) == release[name], name
    assert json.loads((CROSS / "Evidence.json").read_bytes())["unpriced_after_entry"] == 0
    sessions = {r["Date"]: r for r in rows(PANEL)}
    assert len(sessions) == 2902 and sorted(sessions) == list(sessions)
    months = defaultdict(list)
    for day in sessions:
        months[day[:7]].append(day)
    grouped = defaultdict(list)
    for r in rows(CROSS / "Outcomes.csv"):
        if r["months"] == "12":
            grouped[r["cost"], r["start"]].append((int(r["rank"]), r["ticker"], D(r["cash"])))
    records = {}
    for r in rows(CROSS / "Starts.csv"):
        if r["group"] == "all" and r["months"] == "12":
            key = r["cost"], r["start"]
            assert key not in records
            records[key] = r
    expected = {(c, mon(i)) for c in RATES for i in range(115)}
    assert set(grouped) == set(records) == expected
    result = {}
    for cost, charge in RATES.items():
        for i in range(115):
            key = cost, mon(i)
            info = records[key]
            assert info["signal"] == months[mon(i-1)][-1] < info["entry"] == months[mon(i)][0]
            assert info["ranking_base"] == months[mon(i-13)][-1]
            assert info["end"] == months[mon(i+11)][-1]
            data = sorted(grouped[key])
            assert [x[0] for x in data] == list(range(1, len(data)+1))
            assert len(data) == int(info["eligible"]) == len(set(x[1] for x in data))
            assert all(x[2].is_finite() and x[2] > 0 for x in data)
            prior = [(name, amount) for _, name, amount in data]
            spy, qqq = [control(sessions, info["entry"], info["end"], t, charge) for t in ("SPY", "QQQ")]
            assert prior[0][0] == info["leaders"].split("+")[0]
            assert max(v for _, v in prior) == D(info["best_cash"])
            result[key] = prior, spy, qqq
    return result


@lru_cache(None)
def weights(n, k):
    assert 1 <= k <= n
    # Rank i+1 wins iff included and all other k-1 names rank below it.
    counts = tuple(comb(n-1-i, k-1) for i in range(n))
    denominator = comb(n, k)
    assert sum(counts) == denominator
    return counts, denominator


def expected(ordered, k):
    counts, total = weights(len(ordered), k)
    return sum(amt * count for (_, amt), count in zip(ordered, counts) if count) / total


def price_list(ordered, k, spy, qqq):
    n = len(ordered)
    counts, total = weights(n, k)
    oracle = sorted(ordered, key=lambda item: (-item[1], item[0]))
    after = {item[0]: i for i, item in enumerate(oracle)}
    agree = sum(comb(sum(after[other] > after[name] for other, _ in ordered[i+1:]), k-1)
                for i, (name, _) in enumerate(ordered) if counts[i])
    def chance(group, threshold, inclusive=False):
        return D(sum(w for (_, v), w in zip(group, counts)
                     if v > threshold or (inclusive and v == threshold))) / total
    return dict(cash=expected(ordered, k), beat_cash=chance(ordered, BASE),
                beat_spy=chance(ordered, spy), beat_qqq=chance(ordered, qqq),
                hit=chance(ordered, TARGET, True), oracle=expected(oracle, k),
                oracle_hit=chance(oracle, TARGET, True), agree=D(agree) / total, spy=spy, qqq=qqq)


def challenge():
    # Order encodes the known prior ranking. Outcomes can disagree or tie.
    toy = [("C", D(30000)), ("A", D(88000)), ("B", D(88000)), ("D", D(40000))]
    for k in range(1, 5):
        all_lists = list(combinations(toy, k))
        before = [s[0] for s in all_lists]
        after = [min(s, key=lambda p: (-p[1], p[0])) for s in all_lists]
        out = price_list(toy, k, D(40000), D(88000))
        assert out["cash"] == sum(v for _, v in before) / len(before)
        assert out["oracle"] == sum(v for _, v in after) / len(after)
        assert out["agree"] == D(sum(a == b for a, b in zip(before, after))) / len(before)
        assert out["hit"] == out["beat_spy"] and out["beat_qqq"] == 0
    assert out["oracle"] > TARGET-1 and out["cash"] < BASE and out["agree"] == 0


def mean(seq):
    values = list(seq)
    return sum(values) / len(values)


def paired_delta(group):
    return group[0][1] - expected(group, 8)


def stress(series, labels):
    # Delete before ranking and reevaluate each smaller uniform eight-name baseline.
    # If already absent from the roster for a date, that date stays unchanged.
    return {name: mean(paired_delta([t for t in group if t[0] != name])
                       for group in series) for name in sorted(labels)}

def rounded(obj):
    if isinstance(obj, D):
        return f"{obj:.9f}"
    if isinstance(obj, dict):
        return {k: rounded(v) for k,v in obj.items()}
    if isinstance(obj, list):
        return [rounded(v) for v in obj]
    return obj


def summarize(ordered, metrics, labels, omit):
    starts = list(ordered)
    result = {"starts": len(ordered), "widths": {}}
    for tag in WIDTHS:
        group = [metrics[t][tag] for t in starts]
        result["widths"][tag] = {name: mean(row[name] for row in group) for name in NAMES}
    gap = {t: metrics[t]["all"]["cash"] - metrics[t]["8"]["cash"] for t in starts}
    edge = result["widths"]["all"]
    worst = min(starts, key=lambda t: metrics[t]["all"]["cash"])
    best = max(starts, key=gap.get)
    worse = min(starts, key=gap.get)
    result.update(mean_gain_full=edge["cash"]-BASE, full_vs_spy=edge["cash"]-edge["spy"],
                  full_vs_qqq=edge["cash"]-edge["qqq"], mean_edge=mean(gap.values()),
                  hindsight_edge=edge["oracle"]-result["widths"]["8"]["oracle"],
                  positive_edge=sum(v>0 for v in gap.values()), negative_edge=sum(v<0 for v in gap.values()),
                  best_edge_start=best, best_edge=gap[best], worst_edge_start=worse, worst_edge=gap[worse],
                  mean_edge_without_best=mean(v for t,v in gap.items() if t!=best),
                  losses=sum(metrics[t]["all"]["cash"] < BASE for t in starts), weakest_start=worst,
                  weakest_name=ordered[worst][0][0], weakest_net=metrics[worst]["all"]["cash"]-BASE)
    if omit:
        deletions = stress(list(ordered.values()), labels)
        lo, hi = min(deletions, key=deletions.get), max(deletions, key=deletions.get)
        result["omit"] = dict(count=len(labels), worst=lo, worst_edge=deletions[lo], best=hi,
                              best_edge=deletions[hi], positive_edges=sum(z>0 for z in deletions.values()),
                              all_edges=deletions)
    return result


def calculate():
    challenge()
    studies = inputs()
    labels = {ticker for (group, _, _) in studies.values() for ticker,_ in group}
    assert len(labels) == 128
    summary, windows = {}, []
    for cost in RATES:
        periods = {"january": [], "early": [], "late": [], "rolling": []}
        metrics = {}
        for i in range(115):
            start = mon(i)
            prior, spy, qqq = studies[cost, start]
            n = len(prior)
            if i % 12 == 0:
                periods["january"].append(start)
                periods["early" if i<60 else "late"].append(start)
            periods["rolling"].append(start)
            metrics[start] = {}
            for tag in WIDTHS:
                k = n if tag=="all" else int(tag)
                out = price_list(prior, k, spy, qqq)
                metrics[start][tag] = out
                windows.append(dict(cost=cost, start=start, width=tag, n=n, winner=prior[0][0], **out))
                assert out["cash"] <= out["oracle"] and out["hit"] <= out["oracle_hit"]
            assert metrics[start]["1"]["agree"] == 1
            assert metrics[start]["all"]["agree"] in (0, 1)
        summary[cost] = {}
        for title, dates in periods.items():
            groups = {t: studies[cost,t][0] for t in dates}
            summary[cost][title] = summarize(groups, metrics, labels, title in ("january", "rolling"))
    return rounded(windows), rounded(summary)


def artifacts():
    dates, summary = calculate()
    buf = StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=list(dates[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(dates)
    return {"Windows.csv":buf.getvalue(), "Result.json":json.dumps(summary, indent=2)+"\n"}

