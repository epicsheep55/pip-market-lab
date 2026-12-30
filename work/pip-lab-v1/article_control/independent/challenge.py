"""Cross-check the published table after the independent result was sealed."""
import hashlib
import json
import runpy
import sys
from fractions import Fraction as F
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
BASE = runpy.run_path(str(HERE / "referee.py"))
require = BASE["require"]
usd, ticket = BASE["usd"], BASE["ticket"]
YEARS, COSTS = BASE["YEARS"], BASE["COSTS"]
START, RANKS = BASE["START"], BASE["RANKS"]
WINDOWS = (YEARS[:5], YEARS[5:], YEARS)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def check_all(actual, predicted, where="root"):
    if isinstance(predicted, dict):
        require(actual.keys() == predicted.keys(), where)
        return sum(check_all(actual[k], v, where + "." + k) for k, v in predicted.items())
    if isinstance(predicted, list):
        require(len(actual) == len(predicted), where)
        return sum(check_all(a, b, where + "." + str(i))
                   for i, (a, b) in enumerate(zip(actual, predicted)))
    require(type(actual) is type(predicted) and actual == predicted, (where, actual, predicted))
    return 1


def reconcile(prices, receipt):
    def remap(counts):
        return dict(at=counts["equal"], below=counts["below"], above=counts["above"])
    expected = {}
    for tag, rate in COSTS.items():
        expected[tag] = []
        for years in WINDOWS:
            src = receipt["results"][f"{tag} {years[0]}-{years[-1]}"]
            fxd = src["fixed"]
            # The operator's order minimum also covers the all-available comparator.
            smallest = F(src["cheapest_order"])
            balance = START
            for y in years:
                tickets = [ticket(balance, len(prices[y]), rate, x) for x in prices[y]]
                smallest = min(smallest, tickets[0]["invested"])
                balance = sum(r["proceeds"] for r in tickets)
            require(usd(balance) == src["all_available"], "all-available balance")
            central = src["quartile_pairs"]["50"]["midpoint"]
            expected[tag].append(dict(
                start=years[0], finish=years[-1], top=src["top"], target=src["target"],
                average=src["mean"], fee_difference=src["mean_minus_all"], floor=src["minimum"],
                full=src["all_available"], minimum=usd(smallest), median=central,
                fixed_hits=fxd["at_least_goal"], fixed_middle=fxd["median"],
                fixed_place=fxd["above"] + 1, fixed_results=fxd["usd_by_ranks"],
                qualifying=src["at_least_goal"], positions=src["combinations"],
                others=remap(src["vs_top"]), hurdle=remap(src["vs_goal"]),
                passed=F(src["top"]) >= src["target"],
                above_middle=F(src["top"]) > max(F(central), F(fxd["median"]))))
    all_rows = [row for cost in expected.values() for row in cost]
    parent = HERE.parent
    lock = parent / "Inputs.json"
    for path, digest in load(lock).items():
        require(sha(BASE["LAB"] / path) == digest, path)
    predicted = dict(controls=expected, hash=sha(lock), promotion=False,
                     upper_half_all=all(r["above_middle"] for r in all_rows),
                     meets_every_target=all(r["passed"] for r in all_rows))
    return check_all(load(parent / "Results.json"), predicted)


def variation(prices, years, rate, test_year, cash):
    book = dict(prices)
    keep = years
    if cash:
        keep = tuple(y for y in years if y != test_year)
    else:
        book[test_year] = prices[test_year][:3]
    fixed = [BASE["ranked"](book, keep, rate, ranks) for ranks in RANKS]
    top = fixed[0]
    if not cash:
        require(BASE["ranked"](prices, years, rate, RANKS[0]) == top, "top changed")
    goal = 40000 + len(years)*48000
    rows, floor, order_min = BASE["schedule"](book, keep, rate)
    panel = BASE["Panel"](rows)
    require(panel.extrema()[0] == floor, "minimum")
    require(panel.size == (10**7 if len(years) == 10 else 1000), "paths")
    counts = panel.vs(top)
    middle = median(fixed)
    return dict(year=test_year, scenario="cash" if cash else "same_three",
                combinations=panel.size, top=usd(top), target=goal, goal_met=top >= goal,
                fixed_median=usd(middle), above_fixed_median=top > middle,
                fixed_place=1+sum(x > top for x in fixed), cheapest_order=usd(order_min),
                vs_top=counts, above_more_than_half=counts["below"] > panel.size//2)


def main():
    require(sys.version_info[:2] == (3, 12), "Use Python 3.12")
    require(sha(HERE / "Challenge.md") == "35b98a979ecf0b8d2ffe110da3bec5d9cb3799780eb1991f177923aaaba6104d", "scope")
    require(sha(HERE / "Receipt.json") == "94a4d719d9e7ae1a3b68b486bb56abb7d735729f5284f7421f73f9c94ab1889c", "base")
    base = load(HERE / "Receipt.json")
    for name, digest in base["input_sha256_relative_to_lab"].items():
        require(sha(BASE["LAB"] / name) == digest, name)
    prices, _ = BASE["price_sources"]()
    checks = reconcile(prices, base)
    tests = {}
    for label, rate in COSTS.items():
        for years in WINDOWS:
            name = f"{label} {years[0]}-{years[-1]}"
            tests[name] = [variation(prices, years, rate, y, cash)
                           for y in years if len(prices[y]) == 5 for cash in (False, True)]
    count = sum(map(len, tests.values()))
    require(count == 64, "sensitivity count")
    paths = ("challenge.py", "Challenge.md", "Receipt.json", "../Results.json", "../Inputs.json")
    report = dict(matched_fields=checks, sensitivities=count, results=tests,
                  sha256={key: sha(HERE / key) for key in paths})
    raw = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode()
    path = HERE / "Match.json"
    if sys.argv[1:] == ["--save"]:
        with path.open("xb") as out:
            out.write(raw)
    else:
        require(sys.argv[1:] == [] and path.read_bytes() == raw, "verification")
    print(checks, "fields,", count, "year challenges,", sha(path))


if __name__ == "__main__":
    main()
