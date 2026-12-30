"""Illustrative counterexamples for Review.md. No merchant data, external code or network."""

import sys
from fractions import Fraction as F
from math import ceil, isclose, sqrt
from statistics import variance
from pathlib import Path

assert sys.version_info[:2] == (3, 12)


def contribution(discount_points):
    charged = 100 - discount_points
    return F(97, 100)*charged - 55


ordinary, sale, stacked = [contribution(x) for x in (0, 20, 30)]
baseline = 100 * ordinary
capacity = 220
allowed = (capacity*sale - baseline) // (sale - stacked)


def diff(n_stacked):
    return (capacity - n_stacked)*sale + n_stacked*stacked - baseline


assert (ceil(baseline/sale), ceil(baseline/stacked), allowed) == (186, 326, 79)
assert diff(allowed) == F(570, 100) and diff(allowed+1) == -4

# A separate experiment with no binding inventory cap or stacked orders.
# Randomize before exposure, count one observation per person, including zeros.
people = 10_000
a, b = 200, 400
mean_a, mean_b = a*ordinary/people, b*sale/people
delta = mean_b - mean_a
assert delta * people == 640


def variance_of_mean(k, amount):
    rate = F(k, people)
    return amount**2 * rate*(1-rate)/(people-1)


se = sqrt(variance_of_mean(a, ordinary) + variance_of_mean(b, sale))
raw = lambda k, v: [float(v)] * k + [0.0] * (people-k)
assert isclose(se**2, (variance(raw(a,ordinary)) + variance(raw(b,sale)))/people)
lo, hi = [float(delta) + direction * 1.96 * se for direction in [-1, 1]]
assert lo < 0 < hi

out = [
    "Invented counterexamples. Prices and cost inputs are USD.",
    f"Unstacked threshold {ceil(baseline/sale)} orders. All stacked {ceil(baseline/stacked)}.",
    f"At {capacity} orders, {allowed} stacked yields {float(diff(allowed)):+.2f}.",
    f"At {capacity} orders, {allowed+1} stacked yields {float(diff(allowed+1)):+.2f}.",
    f"Independent split example. Mean contribution {float(mean_a):.3f} vs {float(mean_b):.3f}.",
    f"Difference {float(delta):+.3f}, standard error {se:.5f}, approximate 95% interval [{lo:.4f}, {hi:.4f}].",
    f"Per {people} treated, {float(delta)*people:+.2f}, interval [{lo*people:.2f}, {hi*people:.2f}].",
    f"Nine extra full refunds with no resale or fee recovery, no handling cost, change that point estimate to {float(delta)*people - 9*80:+.2f}.",
]
(Path(__file__).resolve().parent / "Examples.txt").write_text("\n".join(out)+"\n", encoding="utf-8", newline="\n")
