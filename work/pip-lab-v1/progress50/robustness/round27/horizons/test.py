import csv
import json
import sys
from collections import defaultdict
from decimal import Decimal as D
from pathlib import Path
from unittest import TestCase, main

from module import START, END, analyze, compare, paired, reuse, tail


class TestOverlap(TestCase):
    def test_time_alone_does_not_match(self):
        a = {START: {"symbol": "X", "net": "1"}}
        b = {START: {"symbol": "Y", "net": "1"}}
        self.assertEqual(paired(a, b), {})

    def test_boundary_is_decision(self):
        rows = {(t, "A"): (D(1), D(2)) for t in ("2026-07-31T18:00Z", START, END)}
        self.assertEqual(list(tail(rows)), [(START, "A")])

    def test_sum_of_lower_and_set_change(self):
        a = {("1", "A"): (D(2), D(-1)), ("2", "B"): (D(-4), D(3))}
        b = {("1", "A"): (D(6), D(-2)), ("2", "X"): (D(2), D(3))}
        r = compare(a, b)
        self.assertEqual((r["tail_lower"], r["restart_lower"], r["restart_minus_tail"]),
                         ("-5", "0", "5"))
        self.assertEqual((r["shared_delta"], r["set_delta"]), ("-1", "6"))
        self.assertEqual((r["tail_only"], r["restart_only"]), (["2 B"], ["2 X"]))

    def test_same_lower_different_other(self):
        x, y = {(START, "A"): (D(1), D(2))}, {(START, "A"): (D(1), D(3))}
        r = compare(x, y)
        self.assertEqual((r["shared"], r["same_lower"], r["same_both"]), (1, 1, 0))
        counts = reuse([x, x, y, {(START, "C"): (D(1), D(2))}])
        self.assertEqual((counts["distinct"], counts["repeat_lower"], counts["repeat_both"]),
                         (2, 2, 1))

    def test_omit_unpaired(self):
        self.assertEqual(paired({START: {"symbol": "A", "net": "1"}}, {}), {})

    def test_missing_cell(self):
        with self.assertRaises(ValueError):
            analyze({})

    def test_missing_net(self):
        a = {START: {"symbol": "A", "net": "NaN"}}
        with self.assertRaises(ValueError):
            paired(a, a)


def source():
    path = Path(__file__).resolve().parents[3] / "source" / "Sales.csv"
    cases = defaultdict(lambda: ({}, {}))
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            key = tuple(row[k] for k in ("window", "signal", "mode", "micro"))
            book = cases[key][("kucoin", "binance").index(row["execution"])]
            if row["decision"] in book:
                raise ValueError("Duplicate decision")
            book[row["decision"]] = row
    return analyze(cases)


if __name__ == "__main__":
    if sys.argv[1:] == ["--source"]:
        print(json.dumps(source(), indent=2))
    else:
        main()
