from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import csv
import hashlib
import json
import sys
import unittest

spec = spec_from_file_location("horizons", Path(__file__).with_name("module.py"))
audit = module_from_spec(spec)
spec.loader.exec_module(audit)


def sale(entry, exit_time, reason="time"):
    return dict(window="full", entry=entry, exit=exit_time, reason=reason)


class Exposure(unittest.TestCase):
    def test_empty_windows(self):
        r = audit.analyze({key: [] for key in audit.CASES})
        self.assertEqual(sum(map(len, r.values())), 52)
        self.assertEqual(r["kucoin|0"]["2025-12"]["vacant_days"], 121)
        self.assertEqual(r["binance|200"]["2026-08"]["vacant_days"], 122)

    def test_midnight_time_sale_carries_without_new_exposure(self):
        r = audit.windows([sale("2025-11-30T19:00Z", "2025-12-01T00:00Z")])
        old, new = r["2025-08"], r["2025-12"]
        self.assertEqual((old["carry_out"], old["held_hours"], old["no_sale_days"]), (1, 5, 122))
        self.assertEqual((new["carry_in"], new["held_hours"], new["no_sale_days"]), (1, 0, 120))
        self.assertEqual((new["vacant_days"], new["no_buy_days"]), (121, 121))

    def test_midnight_stop(self):
        r = audit.windows([sale("2025-11-30T19:00Z", "2025-12-01T00:00Z", "stop")])["2025-12"]
        self.assertEqual((r["vacant_days"], r["vacant_ex_stop"], r["held_hours"]), (120, 121, 1))

    def test_same_hour_stop(self):
        r = audit.windows([sale("2026-08-01T01:00Z", "2026-08-01T01:00Z", "stop")])["2026-08"]
        self.assertEqual((r["vacant_days"], r["vacant_ex_stop"], r["held_hours"]), (121, 122, 1))
        self.assertEqual((r["carry_in"], r["no_sale_days"], r["no_buy_days"]), (0, 121, 121))

    def test_two_holdings_one_day(self):
        a = sale("2025-08-01T01:00Z", "2025-08-01T03:00Z", "stop")
        b = sale("2025-08-01T07:00Z", "2025-08-01T08:00Z", "stop")
        r = audit.windows([a, b])["2025-08"]
        self.assertEqual((r["vacant_days"], r["vacant_ex_stop"], r["held_hours"]), (121, 121, 5))
        self.assertEqual((r["no_buy_days"], r["no_sale_days"]), (121, 121))

    def test_stop_overlap(self):
        with self.assertRaises(ValueError):
            audit.windows([sale("2025-08-01T01:00Z", "2025-08-01T07:00Z", "stop"),
                           sale("2025-08-01T07:00Z", "2025-08-02T07:00Z")])

    def test_incomplete_sale(self):
        with self.assertRaises(ValueError):
            audit.windows([sale("2026-11-30T01:00Z", "2026-12-01T01:00Z")])


def archived():
    root = Path(__file__).resolve().parents[3] / "ideas" / "round47"
    pins = {"Release.json": "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c",
            "Agreement.json": "2d4a0f1640f1e20450995b5c423f919cd792a0733dcecf03f966018073e6ec0a"}
    for name, expected in pins.items():
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != expected:
            raise ValueError("Archive pin differs")
    receipt = json.loads((root / "Release.json").read_text(encoding="utf-8"))
    path = root / "Sales.csv"
    if hashlib.sha256(path.read_bytes()).hexdigest() != receipt["files"]["Sales.csv"]:
        raise ValueError("Sale archive differs")
    cases = {key: [] for key in audit.CASES}
    with path.open(encoding="utf-8-sig", newline="") as src:
        for row in csv.DictReader(src):
            if row["window"] == "full":
                cases[row["feed"], row["micro"]].append(row)
    for case, results in audit.analyze(cases).items():
        values = list(results.values())
        vacancy = [r["vacant_days"] for r in values]
        print(case, len(values), "windows, vacancy range", min(vacancy), max(vacancy),
              "stop sensitive", sum(r["vacant_days"] != r["vacant_ex_stop"] for r in values),
              "final", values[-1])


if __name__ == "__main__":
    if sys.argv[1:] == ["--archive"]:
        archived()
    else:
        unittest.main()
