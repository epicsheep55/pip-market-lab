import csv
from decimal import Decimal
import hashlib
from importlib.util import module_from_spec, spec_from_file_location
from itertools import product
import json
from pathlib import Path
import sys
import unittest

spec = spec_from_file_location("horizons", Path(__file__).with_name("module.py"))
audit = module_from_spec(spec)
spec.loader.exec_module(audit)


def sale(day, net, at="01", exit_day="04"):
    return dict(entry=f"2026-08-{day}T{at}:00Z", exit=f"2026-08-{exit_day}T01:00Z",
                debit="0.500", credit=str(Decimal("0.500") + Decimal(net)), net=net)


def fixture(rows):
    return {k: list(rows) for k in product(audit.STARTS, audit.FEEDS, audit.FEES)}


class SingleDate(unittest.TestCase):
    def test_all_cells_exact_zero(self):
        r = audit.analyze(fixture([sale("01", "0.1"), sale("02", "0.01"), sale("03", "-0.01")]))
        self.assertEqual(len(r), 6)
        for key, panel in r.items():
            self.assertEqual(panel["simultaneous"], ["2026-08-01"])
            self.assertEqual(panel["max_hits"], 4 if key.endswith("|all") else 2)

    def test_midnight_and_adjacent_utc_dates(self):
        rows = [sale("01", "0.04", "23", "02"), sale("02", "0.02", "00", "03"),
                sale("03", "-0.03", "01", "04")]
        panel = audit.analyze(fixture(rows))["full|all"]
        self.assertEqual(panel["simultaneous"], ["2026-08-01"])

    def test_same_day_losses_removed_together(self):
        rows = [sale("01", "0.05"), sale("01", "-0.04", "19"), sale("02", "0.02")]
        p = audit.analyze(fixture(rows))["restart|0"]
        self.assertEqual((p["max_hits"], p["leaders"], p["simultaneous"]), (0, [], []))

    def test_disjoint_dates_and_ties(self):
        cases = fixture([sale("01", "0.1")])
        for m in audit.FEES:
            cases["full", "binance", m] = [sale("02", "0.1")]
        p = audit.analyze(cases)["full|all"]
        self.assertEqual(p["max_hits"], 2)
        self.assertEqual(p["leaders"], ["2026-08-01", "2026-08-02"])
        self.assertEqual(p["simultaneous"], [])
        self.assertEqual(p["singles"]["full|binance|200"], ["2026-08-02"])

    def test_tiny_retained_gain(self):
        p = audit.analyze(fixture([sale("01", "0.01"), sale("02", "0.000000000001")]))["full|all"]
        self.assertEqual(p["max_hits"], 0)

    def test_initial_loss_not_erased_gain(self):
        p = audit.analyze(fixture([sale("01", "-0.01")]))["full|all"]
        self.assertEqual((p["max_hits"], p["leaders"]), (0, []))

    def test_wrong_offset(self):
        r = dict(sale("02", "0.01"), entry="2026-08-02T00:00+03:00")
        with self.assertRaises(ValueError):
            audit.analyze(fixture([r]))

    def test_mismatched_credit(self):
        with self.assertRaises(ValueError):
            audit.analyze(fixture([dict(sale("01", "0.1"), credit="0.501")]))


def archived():
    path = Path(__file__).resolve().parents[3] / "ideas" / "round47"
    hashes = {"Release.json": "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c",
              "Agreement.json": "2d4a0f1640f1e20450995b5c423f919cd792a0733dcecf03f966018073e6ec0a"}
    for name, expected in hashes.items():
        if hashlib.sha256((path / name).read_bytes()).hexdigest() != expected:
            raise ValueError("Archive verification failed")
    receipt = json.loads((path / "Release.json").read_text(encoding="utf-8"))
    src = path / "Sales.csv"
    if hashlib.sha256(src.read_bytes()).hexdigest() != receipt["files"]["Sales.csv"]:
        raise ValueError("Sale file verification failed")
    cases = {}
    with src.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            cases.setdefault((row["window"], row["feed"], row["micro"]), []).append(row)
    print(json.dumps(audit.analyze(cases), indent=2))


if __name__ == "__main__":
    if sys.argv[1:] == ["--archive"]:
        archived()
    else:
        unittest.main()
