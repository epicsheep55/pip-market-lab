"""PIP-529 independent recurrence. No scorer import or network I/O."""
import ast
import csv
import hashlib
import io
import itertools
import json
import math
from collections import defaultdict
from fractions import Fraction as Q
from functools import lru_cache
from pathlib import Path


HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
CROSS = LAB / "teams/company_only/cross"
MEMBERS = LAB / "teams/historical_membership"
WIDTHS = ("1", "8", "32", "all")
METRICS = ("cash", "beat_cash", "beat_spy", "beat_qqq", "hit", "oracle", "oracle_hit", "agree")


def pinned(path, digest):
    data = path.read_bytes()
    assert hashlib.sha256(data).hexdigest() == digest, path.name
    return data.decode("utf-8-sig")


def roster():
    src = pinned(MEMBERS / "coverage.py", "f8302d582cdc273e15bb65c6d064be4c5bf16688faa0eab67c2d64546e1b4193")
    decl, = (node.value for node in ast.parse(src).body if isinstance(node, ast.Assign)
             and getattr(node.targets[0], "id", "") == "COMPANIES")
    assert decl.func.attr == "split"
    symbols = set(ast.literal_eval(decl.func.value).split())
    coverage = json.loads(pinned(MEMBERS / "Coverage.json", "4dc93467830174646d23976b548faada6469a54f0379ed0d6fcd8c52d7350bc2"))
    assert len(symbols) == coverage["companies"] == 128
    assert coverage["script_sha256"] == hashlib.sha256(src.encode()).hexdigest()
    assert coverage["complete"] + len(coverage["incomplete"]) == len(symbols)
    return symbols, coverage["incomplete"]


def month(i):
    year, offset = divmod(2016*12 + i, 12)
    return f"{year:04}-{offset+1:02}"


def covered(missing, first, last):
    return (missing["first_within_window"] <= first <= last <= missing["last_within_window"]
            and not any(first <= d <= last for d in missing["internal_missing"]))


def past_only(rows, eligible):
    # Deliberately access neither the future payoff nor the adjacent historical
    # holding. Prior rank and prior_cash use different opening sessions.
    rank_map = {int(row["rank"]):row["ticker"] for row in rows}
    if (len(rows) != len(rank_map) or set(rank_map.values()) != eligible
            or len(rank_map) != len(eligible) or set(rank_map) != set(range(1,len(eligible)+1))):
        raise ValueError("invalid prior roster")
    return tuple(rank_map[i] for i in range(1, len(eligible)+1))


@lru_cache(None)
def masses(n, k):
    # Count ordered draws of distinct names. The highest prior has k possible
    # locations in each draw. Successively condition on skipping another rank.
    assert 1 <= k <= n
    total = math.perm(n, k)
    counts = [total*k//n]
    for r in range(1,n):
        count, rem = divmod(counts[-1]*(n-r-k+1), n-r)
        assert not rem and count >= 0
        counts.append(count)
    assert sum(counts) == total
    return total, tuple(counts)


def stats(order, values, k, spy, qqq):
    if set(order) != set(values) or len(order) != len(values):
        raise ValueError("missing outcome")
    by_result = sorted(order, key=lambda s: (-values[s], s))
    idx = {s:i for i,s in enumerate(by_result)}
    total, weights = masses(len(order), k)
    record = [0]*8
    for i, (ticker, best, weight) in enumerate(zip(order, by_result, weights, strict=True)):
        if not weight:
            break
        x, y = values[ticker], values[best]
        for j, item in enumerate((x, x > 40000, x > spy, x > qqq, x >= 88000, y, y >= 88000)):
            record[j] += weight*item
        # A shared winner must avoid the union of all names preferred by either
        # ordering. Its recurrence index is the size of this forbidden union.
        forbidden = set(order[:i]) | set(by_result[:idx[ticker]])
        record[7] += weights[len(forbidden)]
    out = tuple(Q(v, total) for v in record)
    assert out[0] <= out[5] and out[4] <= out[6] and 0 <= out[7] <= 1
    return out


def controls():
    order = tuple("BDAC")
    adverse = dict(zip(order, (20000,44000,94000,120000)))
    tied = dict(zip(order, (40000,88000,88000,42000)))
    subsets = 0
    class Masked(dict):
        def __getitem__(self, field):
            assert field in ("rank","ticker"), "future read"
            return super().__getitem__(field)
    for values in (adverse, tied, dict(reversed(list(tied.items())))):
        rows = [Masked(ticker=s, rank=i+1, cash=values[s], prior_cash=-i, next_cash=10**i)
                for i,s in enumerate(order)]
        assert past_only(rows[::-1], set(order)) == order
        for k in range(1,5):
            direct = []
            for subset in itertools.combinations(sorted(order),k):
                subsets += 1
                picked = min(subset, key=order.index)
                best = min(subset, key=lambda name:(-values[name],name))
                x, y = values[picked], values[best]
                direct.append((x, x>40000, x>44000, x>88000, x>=88000, y, y>=88000, picked==best))
            assert stats(order, values, k, 44000, 88000) == tuple(
                Q(sum(z),len(z)) for z in zip(*direct,strict=True))
    one, all_four = [stats(order, adverse, k, 44000, 88000) for k in (1,4)]
    assert one[0] == one[5] == 69500 and all_four[0] == 20000 and all_four[5] == 120000
    for test in (lambda:past_only(rows[:-1],set(order)),
                 lambda:past_only(rows+[rows[0]],set(order)),
                 lambda:past_only(rows[:-1]+[dict(rows[-1],rank=1)],set(order)),
                 lambda:stats(order, {"B":1}, 2, 1, 1)):
        try:
            test()
        except ValueError:
            continue
        raise AssertionError("retained incomplete or duplicate panel")
    return subsets


def reconstruct():
    pinned(HERE.parent / "Scope.md","c50ede0df6654c77338d07646e476f5070c21802688feebf922a539c9676172c")
    names, gaps = roster()
    days = defaultdict(list)
    prices = {}
    source = pinned(LAB / "multi_asset/Adjusted.csv", "09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58")
    for row in csv.DictReader(io.StringIO(source)):
        d = row["Date"]
        if d > "2026-06-30":
            continue
        assert d not in prices
        days[d[:7]].append(d)
        prices[d] = tuple(Q(row[s]) for s in ("SPY","QQQ"))
        assert min(prices[d]) > 0
    assert list(prices) == sorted(prices)
    start_csv = pinned(CROSS / "Starts.csv", "5dd8dd8485af9cde9acd3a10a24a45baa542f973464deaba98b5a1ff2263c215")
    starts = {}
    for row in csv.DictReader(io.StringIO(start_csv)):
        if row["group"] == "all" and row["months"] == "12":
            key = row["cost"], row["start"]
            assert key not in starts
            starts[key] = row
    outcomes = pinned(CROSS / "Outcomes.csv", "bba19c4ad36d6d64131e5cd08ef45510373214ddcbe77fc8eaf673388fa3acc2")
    groups = defaultdict(list)
    for row in csv.DictReader(io.StringIO(outcomes)):
        if row["months"] == "12":
            groups[(row["cost"],row["start"])].append(row)
    assert set(groups) == set(starts) == {(cost,month(i)) for i in range(115) for cost in ("standard","stress")}
    assert sum(len(rows) for rows in groups.values()) == 28988
    expected = {}
    for i in range(115):
        a,b = days[month(i-13)][-1], days[month(i-1)][-1]
        entry, end = days[month(i)][0],days[month(i+11)][-1]
        assert a < b < entry < end <= "2026-06-30"
        missing = {s for s,g in gaps.items() if not covered(g,a,b)}
        eligible = names - missing
        frozen = None
        for cost, bps in (("standard",5),("stress",20)):
            key = cost,month(i)
            metadata, rows = starts[key],groups[key]
            assert [metadata[k] for k in ("ranking_base","signal","entry","end")] == [a,b,entry,end]
            assert set(filter(None,metadata["missing_prior"].split("+"))) == missing
            assert int(metadata["eligible"]) == len(eligible)
            order = past_only(rows,eligible)
            assert order[:5] == tuple(metadata["leaders"].split("+"))
            if frozen is not None:
                assert frozen == order
            frozen = order
            # Only after commitment test outcome coverage. A future gap must halt.
            if not all(covered(gaps[s],entry,end) for s in eligible & gaps.keys()):
                raise ValueError("future gap on eligible holding")
            outcomes_by_name = {r["ticker"]:Q(r["cash"]) for r in rows}
            spy, qqq = (39999*exit_px*(10000-bps)/(entry_px*(10000+bps))-1
                        for entry_px,exit_px in zip(prices[entry],prices[end],strict=True))
            n = len(order)
            for width in WIDTHS:
                out = stats(order, outcomes_by_name, n if width=="all" else int(width), spy, qqq)
                expected[key+(width,)] = dict(n=n,winner=order[0],spy=spy,qqq=qqq,
                                              **dict(zip(METRICS,out,strict=True)))
    return expected


def run():
    subsets = controls()
    expected = reconstruct()
    fields = ("cost","start","width","n","winner") + METRICS + ("spy","qqq")
    rows = primary = numbers = 0
    with (HERE.parent / "Windows.csv").open(encoding="utf-8-sig",newline="") as f:
        actual = csv.DictReader(f)
        assert tuple(actual.fieldnames) == fields
        for row in actual:
            key = tuple(row[name] for name in fields[:3])
            assert key in expected and None not in row, key
            target = expected.pop(key)
            assert row["winner"] == target["winner"] and row["n"] == str(target["n"]), key
            for name in fields[5:]:
                raw = row[name]
                assert len(raw.partition(".")[2]) == 9 and raw.partition(".")[2].isdigit(), (key,name)
                assert abs(Q(raw) - target[name]) <= Q(1,2*10**9), (key,name)
                numbers += 1
            rows += 1
            primary += int(row["start"].endswith("-01"))
    assert not expected and (rows,primary,numbers,subsets) == (920,80,9200,45)
    return dict(rows=rows, january=primary, numeric=numbers, synthetic_subsets=subsets,
                invalid_panels_rejected=4)


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
