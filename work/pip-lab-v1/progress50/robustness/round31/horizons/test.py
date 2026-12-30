from csv import DictReader
from importlib.util import module_from_spec, spec_from_file_location
from itertools import product
import json
from pathlib import Path
import sys
import unittest

spec = spec_from_file_location("horizons", Path(__file__).with_name("module.py"))
mod = module_from_spec(spec)
spec.loader.exec_module(mod)


def fixture():
    return [dict(decision=f"2026-08-0{i}T00:00Z", symbol="A", net="0.01") for i in range(1, 5)]


class Overlap(unittest.TestCase):
    def test_multiplicity_and_cartesian_mean(self):
        rows = fixture()
        paths = [(0, 1), (0, 1), (0, 2), (2, 3)]
        r = mod.analyze(rows, rows[:2], paths)
        self.assertEqual((r["distinct"], r["same"], r["min"], r["max"], r["mean"]),
                         (3, 2, 0, 2, 1.25))
        brute = sum(len(set(a) & set(b)) for a, b in product(paths, repeat=2)) / 16
        self.assertEqual(r["expected_overlap"], brute)
        self.assertEqual(r["effective_schedules"], 16 / 6)

    def test_all_identical(self):
        rows = fixture()
        r = mod.analyze(rows, rows[:2], [(0, 1)] * 5)
        self.assertEqual((r["same"], r["expected_overlap"], r["forced_entries"],
                          r["effective_schedules"], r["fresh"]), (5, 2, 2, 1, 0))

    def test_forced_observed_only(self):
        rows = fixture()
        r = mod.analyze(rows, rows[:2], [(0, 1), (0, 2)])
        self.assertEqual((r["forced_entries"], r["used_entries"]), (1, 3))

    def test_empty_sample(self):
        rows = fixture()
        r = mod.analyze(rows, rows[:2], [])
        self.assertEqual((r["distinct"], r["mean"], r["expected_overlap"]), (0, None, None))

    def test_bad_indices(self):
        rows = fixture()
        for path in ((-1, 0), (0, 4), (1, 0), (1, 1), (1,)):
            with self.assertRaises(ValueError):
                mod.analyze(rows, rows[:2], [path])

    def test_coin_is_part_of_purchase_identity(self):
        rows = fixture()
        with self.assertRaises(KeyError):
            mod.analyze(rows, [dict(rows[0], symbol="B")], [(0,)])

    def test_fee_restart_reuse(self):
        cases = {key: fixture() for key in product(("full", "restart"), ("kucoin", "binance"), ("0", "200"))}
        cases["restart", "kucoin", "200"][0]["net"] = "0.010000000001"
        r = json.loads(json.dumps(mod.reuse(cases)))
        self.assertEqual((r["rows"], r["distinct"], r["repeated"], r["same_net_repeats"]),
                         (32, 4, 28, 27))
        self.assertEqual((r["across_restarts"][1]["shared"], r["across_restarts"][1]["same_net"],
                          r["restart_only"], r["fresh"]), (4, 3, 0, 0))

    def test_exhaustive_small_overlap(self):
        rows = fixture()
        schedules = [(0, 1), (0, 2), (1, 2), (2, 3)]
        for sample in product(schedules, repeat=3):
            r = mod.analyze(rows, rows[:2], list(sample))
            brute = sum(len(set(a) & set(b)) for a, b in product(sample, repeat=2))
            self.assertEqual(r["expected_overlap"], brute / 9)
            self.assertEqual(r["same"], sample.count((0, 1)))


if __name__ == "__main__":
    if sys.argv[1:] == ["--reuse"]:
        path = Path(__file__).resolve().parents[3] / "ideas" / "round29" / "Sales.csv"
        cases = {}
        with path.open(encoding="utf-8-sig", newline="") as src:
            for row in DictReader(src):
                cases.setdefault((row["window"], row["feed"], row["micro"]), []).append(row)
        print(json.dumps(mod.reuse(cases), indent=2))
    else:
        unittest.main()
