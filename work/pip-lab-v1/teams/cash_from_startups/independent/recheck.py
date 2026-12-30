"""Independent PIP-300 controls. No imports from the study calculator."""
from fractions import Fraction
from itertools import accumulate, repeat
from statistics import median
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys


def verify():
    pressure = []
    # Spending path. Partial final cash is available but cannot meet a full bill.
    gold = {
        0: (10, 0, 48000, 64000),
        4000: (9, 0, 52000, 68000),
        10000: (7, 2000, 58000, 74000),
    }
    for blocked, expected in gold.items():
        liquid = 40000 - blocked
        book = list(accumulate(repeat(-4000, 16), initial=liquid))
        full = sum(x >= 0 for x in book[1:])
        # Negative entries denote unmet bills, never borrowed balances.
        gaps = [40000 - book[m] for m in (12, 16)]
        assert (full, book[full], *gaps) == expected
        assert [liquid + x for x in gaps] == [88000, 104000]
        rates = [Fraction(100 * net, liquid) for net in (4000, *gaps)]
        pressure.append({"blocked": blocked, "liquid": liquid, "first_gain": 4000,
                         "gaps_12_16": gaps, "private_value": None if blocked else 0,
                         "required_net_pct_1_12_16": [f"{float(v):.2f}" for v in rates],
                         "full_bills_and_remainder_if_spending_principal": [full, book[full]],
                         "verified_monthly_income_credit": 0})
        print("Blocked, liquid, full bills, cash left, 12/16 cash gaps, rates:",
              blocked, liquid, full, book[full], *gaps,
              *(f"{float(p):.2f}%" for p in rates))

    # A.3 and A.4, British Business Bank 2025. Units per 100 paid in.
    # Solely use the pooled rows. Residual is approximate due to rounding.
    uk = {}
    for years, count, distributed, total in [
        ("2012-13", 21, 157, 213),
        ("2016-17", 32, 46, 181),
        ("2018-19", 49, 15, 148),
        ("2020-21", 55, 8, 131),
    ]:
        uk[years] = dict(distributed=distributed, total=total,
                         approximate_residual=total - distributed)
        print(years, count, "since inception per 100 paid in:",
              distributed, "distributed,", total - distributed,
              "marked balance,", distributed - 100, "distributions less paid in")

    # Invented counterexample, preserving each fund's TVPI >= DPI.
    dpi, tvpi = [0, 1, 2], [5, 1, 2]
    assert median(tvpi) - median(dpi) == 1
    assert median(t - d for t, d in zip(tvpi, dpi)) == 0

    # Augmentum, GBP thousands. Sum from 2023, receipts from 2024 Note 8.
    cost = sum((5000, 5000, 750))
    assert (cost, 22790 - cost, Fraction(22790, cost)) == (10750, 12040, Fraction(212, 100))

    # SERS, USD, cumulative as of September 30. Order fixed in 2007 by
    # first funding dates Jan 23, Aug 10, Aug 22. No reclassification later.
    table = {
        2007: [(4148893, 541), (8000000, 0), (600000, 0)],
        2009: [(11941494, 541), (15000000, 5922676), (10350000, 0)],
        2012: [(22476359, 12239260), (17000000, 6439746), (21263295, 3593498)],
        2017: [(29012009, 37604294), (18640000, 21263329), (28163295, 16866840)],
    }
    names = ("Abingworth Bioventures V", "CID Greater China Venture Capital Fund II",
             "Pitango Venture Capital Fund V")
    dates = ("2007-01-23", "2007-08-10", "2007-08-22")
    pages = {2007: (69, 70, 73, 74), 2009: (69, 71, 73, 74),
             2012: (60, 60, 62, 63), 2017: (73, 73, 75, 75)}
    checks, source = [], []
    for year, rows in table.items():
        drawn, distributions = map(sum, zip(*rows))
        d0, p0 = max(rows, key=lambda pair: pair[1])
        ratios = [Fraction(distributions, drawn),
                  Fraction(distributions - p0, drawn),
                  Fraction(distributions - p0, drawn - d0)]
        cutoff = f"{year}-09-30"
        for i, (d, p) in enumerate(rows):
            source.append(list(map(str, (cutoff, names[i], dates[i], d, p, pages[year][i], pages[year][3]))))
        checks.append(dict(cutoff=cutoff, drawn=drawn, distributed_value=distributions,
                           largest_distribution=names[rows.index((d0,p0))],
                           above_drawn=distributions-drawn, cash_only=None, remaining_value=None,
                           multiple=f"{float(ratios[0]):.6f}",
                           without_largest_distribution=f"{float(ratios[1]):.6f}",
                           without_largest_fund=f"{float(ratios[2]):.6f}"))
        print(year, drawn, distributions, "all, omit largest distribution total, omit its fund:",
              *(f"{float(x):.8f}" for x in ratios))
    assert drawn - distributions == 80841
    assert sum(p > d for d, p in table[2017]) == 2
    if sys.argv[1:] == ["--compare"]:
        folder = Path(__file__).resolve().parents[1]
        with (folder / "Pension.csv").open(encoding="utf8", newline="") as f:
            assert list(csv.reader(f))[1:] == source
        snapshot = json.loads((folder / "Result.json").read_text(encoding="utf8"))
        hashes = {n: sha256((folder/n).read_bytes()).hexdigest() for n in
                  ("Plan.md", "Followup.md", "Matched.md", "check.py", "Pension.csv")}
        expected = dict(pressure_USD=pressure, SERS_USD=checks, UK_per_100_pooled=uk,
                        Augmentum_GBP=dict(cost=cost*1000, sale=22790000, gross_gain=12040000,
                                           multiple="2.12", sale_credit_day=None), sha256=hashes)
        assert snapshot == expected, "Independent outputs differ from Result.json"
        print("All 84 Pension.csv data fields and the complete Result.json match.")


if __name__ == "__main__":
    verify()
