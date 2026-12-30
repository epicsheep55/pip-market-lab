"""Independent offline audit of matched December portfolios. Python 3.12, no dependencies."""
import csv
import hashlib
import json
import math
import sys
from datetime import date, datetime, timezone
from fractions import Fraction as F
from itertools import combinations, product
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
THREE = LAB / "teams/december_three"
FIVE = LAB / "teams/published_leaders"
PLAN = HERE.parent / "Plan.md"
YEARS = tuple(range(2016, 2026))
RANKS = list(combinations(range(5), 3))
TOP = RANKS[0]
COSTS = {"standard": F(5, 10000), "higher": F(20, 10000)}
START = F(40000)
LOCK = "9b6a666d471bc50b79f0a0aa31e2c7dfef24663643b1f18a5422dcdaf31d1b10"
INPUTS = {}


def require(test, context):
    if not test:
        raise ValueError(str(context))


def read(path):
    raw = path.read_bytes()
    key = path.resolve().relative_to(LAB).as_posix()
    actual = hashlib.sha256(raw).hexdigest()
    require(INPUTS.setdefault(key, actual) == actual, key)
    return raw.decode("utf-8-sig")


def data(path):
    return json.loads(read(path))


def table(path):
    return list(csv.DictReader(read(path).splitlines()))


def seal(path, expected):
    read(path)
    require(INPUTS[path.resolve().relative_to(LAB).as_posix()] == expected.lower(), path)


def keyed(rows, *keys):
    index = {tuple(row[k] for k in keys): row for row in rows}
    require(len(index) == len(rows), ("duplicate keys", keys))
    return index


def gross(row):
    if row["method"] == "annual":
        require(not row["start"] and not row["end"], row)
        return 1 + F(row["percent"]) / 100
    require(row["method"] in {"graph", "ratio"} and not row["percent"], row)
    return F(row["end"]) / F(row["start"])


def price_sources():
    seal(PLAN, LOCK)
    three_lock = data(THREE / "ScoreLock.json")
    five_lock = data(FIVE / "ScoreLock.json")
    seal(THREE / "Freeze.json", three_lock["sha256"]["Freeze.json"])
    freeze = data(THREE / "Freeze.json")
    for name, h in freeze["sha256"].items():
        seal(THREE / name, h)
    receipt = data(THREE / "Receipt.json")
    for name in ("ScoreLock.json", "Register.csv", "Annual.csv", "Positions.csv"):
        seal(THREE / name, receipt["sha256"][name])
    # Source files only. No portfolio results supply factors or rankings.
    plan_rows = [line.strip("|").split("|") for line in read(THREE / "Plan.md").splitlines()
                 if line.startswith("|20")]
    names = {int(year): tickers.strip().split() for year, tickers in plan_rows}
    require(tuple(names) == YEARS and sum(map(len, names.values())) == 46, names)
    original = {}
    gaps = []
    for folder in ("early", "middle", "recent"):
        lock = data(FIVE / folder / "SelectionLock.json")
        seal(FIVE / folder / "Selections.csv", lock["sha256"])
        seal(FIVE / folder / "Outcomes.csv", five_lock["sha256"][folder + "/Outcomes.csv"])
        require(datetime.fromisoformat(lock["utc"]) < datetime.fromisoformat(five_lock["utc"]), folder)
        sel = keyed(table(FIVE / folder / "Selections.csv"), "signal_year", "rank")
        out = keyed(table(FIVE / folder / "Outcomes.csv"), "signal_year", "rank")
        require(sel.keys() == out.keys(), folder)
        for (y, r), selected in sel.items():
            key = (int(y) + 1, int(r))
            row = out[y, r]
            require(selected["ticker"] == row["ticker"], key)
            if not selected["ticker"]:
                require(row["method"] == "missing" and not selected["published"], key)
                gaps.append(key)
                continue
            require(key not in original, key)
            original[key] = (row, selected["published"], selected["url"])
    require(sorted(gaps) == list(product((2016, 2023), range(1, 6))), gaps)
    require(len(original) == 40, "five-name coverage")
    for block, y, published in (("first", 2016, "2015-12-23"), ("second", 2023, "2022-12-29")):
        path = block + "/Outcomes.csv"
        seal(THREE / path, three_lock["sha256"][path])
        for row in table(THREE / path):
            key = (int(row["signal_year"]) + 1, int(row["rank"]))
            require(key in gaps and key[0] == y and key not in original, key)
            original[key] = (row, published, None)
    checked = keyed(table(THREE / "Register.csv"), "year", "rank")
    require(len(original) == len(checked) == 46, "register size")
    closes = dict(zip(range(2015, 2026), (31, 30, 29, 31, 31, 31, 31, 30, 29, 31, 31)))
    prices = {}
    for y, members in names.items():
        require(len(members) == len(set(members)) == (3 if y in (2016, 2023) else 5), y)
        prices[y] = []
        for i, ticker in enumerate(members, start=1):
            row, pub, article = original[y, i]
            r = checked[str(y), str(i)]
            start = date(y - 1, 12, closes[y - 1])
            require(date(y-1, 12, 1) <= date.fromisoformat(pub) <= date(y-1, 12, 29), pub)
            require(date.fromisoformat(pub) < start and pub == r["published"], (y, i))
            require(r["start"] == start.isoformat() and r["end"] == date(y, 12, closes[y]).isoformat(), y)
            require(ticker == r["ticker"] == row["ticker"] and row["method"] == r["method"], (y, i))
            require(r["outcome"] == row["source"] and (not article or article == r["article"]), (y, i))
            factor = gross(row)
            require(factor > 0 and abs(100 * (factor - 1) - F(r["pct"])) <= F(1, 2*10**9), (y, i))
            prices[y].append(factor)
    return prices, names


def ticket(balance, n, rate, factor):
    budget = balance / n
    cost = (budget - 1) / (1 + rate)
    require(cost >= 25, "unfunded entry")
    gross_value = cost * factor
    sale_fee = 1 + rate * gross_value
    cash = gross_value - sale_fee
    require(cash >= 0, "unfunded sale")
    return dict(budget=budget, invested=cost, entry_fee=budget-cost, gross=gross_value,
                exit_fee=sale_fee, proceeds=cash, gain=cash-budget)


def compare_original(prices, names):
    def three_only(filename):
        return [r for r in table(THREE / filename) if r["rule"] == "three"]
    positions = keyed(three_only("Positions.csv"), "cost", "mode", "year", "ticker")
    annual = keyed(three_only("Annual.csv"), "cost", "mode", "year")
    count = 0
    maxdiff = F(0)
    for fee, rate in COSTS.items():
        for mode in ("fresh", "carry"):
            balance = START
            for y in YEARS:
                if mode == "fresh":
                    balance = START
                cash = charges = F(0)
                for idx in TOP:
                    fields = ticket(balance, 3, rate, prices[y][idx])
                    row = positions.pop((fee, mode, str(y), names[y][idx]))
                    cash += fields["proceeds"]
                    charges += fields["entry_fee"] + fields["exit_fee"]
                    for k, v in fields.items():
                        maxdiff = max(maxdiff, abs(F(row[k]) - v))
                        count += 1
                row = annual.pop((fee, mode, str(y)))
                for k, v in dict(open=balance, fees=charges, end=cash, gain=cash-balance,
                                 hit=int(cash-balance >= 48000), roundtrips=3).items():
                    maxdiff = max(maxdiff, abs(F(row[k]) - v))
                    count += 1
                balance = cash
    require(not positions and not annual and maxdiff <= F(1, 2*10**9), float(maxdiff))
    return dict(fields=count, positions=120, annual=40, max_abs_difference_usd=float(maxdiff))


def schedule(prices, years, rate):
    # Every year uses one common denominator across that year's three-stock choices.
    rows = []
    floor = START
    smallest = START
    for y in years:
        quotes = prices[y]
        trades = [ticket(floor, 3, rate, x) for x in quotes]
        smallest = min(smallest, trades[0]["invested"])
        baskets = list(combinations(range(len(quotes)), 3))
        a = [(1-rate) * sum(quotes[i] for i in ix) / (3*(1+rate)) for ix in baskets]
        d = math.lcm(*(x.denominator for x in a))
        s = [int(x * d) for x in a]
        require(all(x > 0 for x in s), y)
        rows.append((d, s))
        floor = sum(sorted(t["proceeds"] for t in trades)[:3])
    return rows, floor, smallest


def prefixes(rows):
    # Prefix: end = ((opening - 3) * s/d) - 3.
    denominator, values = 1, [40000]
    for d, choices in rows:
        values = [(x - 3*denominator)*s - 3*d*denominator for x in values for s in choices]
        denominator *= d
    return denominator, sorted(values)


def suffixes(rows):
    # Reverse each suffix: required starting dollars = (target * D + q) / m.
    # Invert one year at a time: opening = 3 + (ending + 3) * d/s.
    D, pairs = 1, [(1, 0)]
    for d, choices in reversed(rows):
        pairs = [(m*s, d*q + 3*m*(s+d)) for m, q in pairs for s in choices]
        D *= d
    return D, pairs


class Panel:
    """Each suffix ranks the sorted prefix integers in exactly the same order."""
    def __init__(self, schedule_rows):
        cut = len(schedule_rows) // 2
        h, self.u = prefixes(schedule_rows[:cut])
        t, pairs = suffixes(schedule_rows[cut:])
        self.rows = [(m, q*h) for m, q in pairs]
        self.den = h*t
        self.size = len(self.u) * len(self.rows)

    def bounds(self, numer):
        # All integer outputs are (u*m - q). One sorted sweep of required openings.
        tests = []
        for i, (m, q) in enumerate(self.rows):
            cut, rem = divmod(numer+q, m)
            tests.append((cut, rem == 0, i))
        tests.sort()
        left = right = 0
        lo, hi = [0]*len(tests), [0]*len(tests)
        u = self.u
        n = len(u)
        for cut, exact, i in tests:
            while left < n and u[left] < cut:
                left += 1
            if right < left:
                right = left
            while right < n and u[right] <= cut:
                right += 1
            lo[i], hi[i] = (left if exact else right), right
        return lo, hi

    def vs(self, level):
        case = level * self.den
        require(case == int(case), "invalid threshold grid")
        below, through = self.bounds(int(case))
        return dict(below=sum(below), equal=sum(through)-sum(below), above=self.size-sum(through))

    def select(self, k):
        # Return exact 1-based order statistic k and the next observation, even for ties.
        require(1 <= k < self.size, "rank")
        n = len(self.u)
        a = [0]*len(self.rows)
        b = [n]*len(self.rows)
        for _ in range(128):
            mids = [(self.u[(i+j)//2]*m - q, j-i)
                    for i, j, (m, q) in zip(a, b, self.rows) if i < j]
            half = (sum(b) - sum(a) + 1) // 2
            require(half > 0, "empty rank interval")
            for pivot, weight in sorted(mids):
                half -= weight
                if half <= 0:
                    break
            lo, hi = self.bounds(pivot)
            if sum(lo) >= k:
                b = lo
            elif sum(hi) < k:
                a = hi
            else:
                nxt = pivot if sum(hi) > k else min(
                    self.u[j]*m - q for j, (m, q) in zip(hi, self.rows) if j < n)
                return F(pivot, self.den), F(nxt, self.den)
        raise ValueError("rank selection stalled")

    def mean(self):
        return F(sum(self.u) * sum(m for m, q in self.rows)
                 - len(self.u) * sum(q for m, q in self.rows), self.den*self.size)

    def extrema(self):
        low = min(self.u[0]*m-q for m, q in self.rows)
        high = max(self.u[-1]*m-q for m, q in self.rows)
        return F(low, self.den), F(high, self.den)


def ranked(prices, years, rate, ranks):
    x = START
    for y in years:
        eligible = prices[y]
        use = eligible if len(eligible) == 3 or ranks is None else [eligible[i] for i in ranks]
        x = sum(ticket(x, len(use), rate, f)["proceeds"] for f in use)
    return x


def synthetic():
    # Deliberately equal prefixes, suffixes and target ties, including an exact fee break-even.
    rows = [(7, [1, 1, 4, 7]), (10, [4, 5, 5]), (2, [2, 9]), (4, [3, 3, 7])]
    tests = 0
    for case in (rows, [(1, [1, 1]), (1, [1, 1])]):
        panel = Panel(case)
        actual = []
        for factors in product(*(s for _, s in case)):
            x = START
            for f, (d, _) in zip(factors, case):
                x = (x - 3)*f/d - 3
            actual.append(x)
        actual.sort()
        for k in range(1, panel.size):
            require(panel.select(k) == tuple(actual[k-1:k+1]), k)
            tests += 1
        for v in set(actual) | {0, 39988, 40000, 280000, 520000}:
            require(panel.vs(v) == dict(below=sum(x < v for x in actual), equal=actual.count(v),
                                        above=sum(x > v for x in actual)), v)
            tests += 1
    for rate in COSTS.values():
        require(ticket((25*(1+rate)+1)*3, 3, rate, F(1))["invested"] == 25, "exact minimum")
        for budget in (F(8), (25*(1+rate)+1)*3 - F(1, 100)):
            try:
                ticket(budget, 3, rate, F(1))
            except ValueError:
                tests += 1
            else:
                raise ValueError("unfunded order")
    return tests


def usd(amount):
    cents = round(amount * 100)
    return ("-" if cents < 0 else "") + f"{abs(cents)//100}.{abs(cents)%100:02d}"


def summary(prices, years, rate):
    target = 40000 + 48000*len(years)
    fixed = {"".join(str(i+1) for i in ranks): ranked(prices, years, rate, ranks) for ranks in RANKS}
    top = fixed["123"]
    full = ranked(prices, years, rate, None)
    rows, floor, smallest = schedule(prices, years, rate)
    matrix = Panel(rows)
    low, high = matrix.extrema()
    require(floor == low, "minimum path")
    require(matrix.size == (10000 if len(years) == 5 else 10**8), years)
    # Independently derive the exact mean from a three-ticket account at each year's
    # equally weighted gross factor. Each member occurs in six of the ten subsets.
    x = START
    for y in years:
        x = 3 * ticket(x, 3, rate, sum(prices[y]) / len(prices[y]))["proceeds"]
    require(matrix.mean() == x, "mean")
    vs_top, vs_goal = matrix.vs(top), matrix.vs(target)
    fixed_data = dict(usd_by_ranks={k: usd(v) for k, v in fixed.items()},
                      median=usd(median(fixed.values())),
                      other_nine_median=usd(median(v for k, v in fixed.items() if k != "123")),
                      below=sum(v < top for v in fixed.values()), equal=sum(v == top for v in fixed.values()),
                      above=sum(v > top for v in fixed.values()), at_least_goal=sum(v >= target for v in fixed.values()))
    central = {}
    for q in (25, 50, 75):
        k = matrix.size*q//100
        first, second = matrix.select(k)
        central[str(q)] = dict(lower_rank=k, lower=usd(first), upper=usd(second), midpoint=usd((first+second)/2))
    # Direct 10,000-end check for each half. Never build a 100,000,000-end list.
    if len(years) == 5:
        d, raw = prefixes(rows)
        require(d == matrix.den and len(raw) == matrix.size, "prefix size")
        for cutoff, expected in ((target, vs_goal), (top, vs_top)):
            require(expected == dict(below=sum(v < cutoff*d for v in raw), equal=raw.count(cutoff*d),
                                     above=sum(v > cutoff*d for v in raw)), cutoff)
        require(usd(F(raw[4999] + raw[5000], 2*d)) == central["50"]["midpoint"], years)
    return dict(target=target, fixed=fixed_data, combinations=matrix.size, top=usd(top), vs_top=vs_top,
                vs_goal=vs_goal, at_least_goal=vs_goal["equal"]+vs_goal["above"],
                cheapest_order=usd(smallest), minimum=usd(low), maximum=usd(high), quartile_pairs=central,
                mean=usd(x), all_available=usd(full), mean_minus_all=usd(x-full))


def main():
    require(sys.version_info[:2] == (3, 12), "Use Python 3.12")
    prices, names = price_sources()
    read(HERE / "referee.py")
    report = {"arithmetic": compare_original(prices, names), "synthetic_tests": synthetic(),
              "distinct_company_years": sum(map(len, prices.values())), "unchanged_years": [2016, 2023],
              "python": sys.version.split()[0], "input_sha256_relative_to_lab": INPUTS, "results": {}}
    for label, rate in COSTS.items():
        for years in (YEARS[:5], YEARS[5:], YEARS):
            key = f"{label} {years[0]}-{years[-1]}"
            row = summary(prices, years, rate)
            print(key, row["top"], row["fixed"]["median"], row["vs_top"], row["at_least_goal"],
                  row["quartile_pairs"]["50"]["midpoint"], row["mean"], row["all_available"], flush=True)
            report["results"][key] = row
    output = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode()
    path = HERE / "Receipt.json"
    if sys.argv[1:] == ["--save"]:
        path.write_bytes(output)
    else:
        require(sys.argv[1:] == [] and path.read_bytes() == output, "receipt mismatch")
    print("sha256", hashlib.sha256(output).hexdigest())


if __name__ == "__main__":
    main()
