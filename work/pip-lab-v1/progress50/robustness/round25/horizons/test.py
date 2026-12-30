"""Synthetic checks plus optional reconciliation of the supplied ledger files."""
import csv
import json
import sys
from pathlib import Path
from unittest import TestCase, main

from module import compare, check, START, END


prior = dict(decision="2026-07-30T18:00Z", entry="2026-07-30T19:00Z",
             exit="2026-07-31T17:00Z", symbol="A", net="0.90")
cross = dict(decision="2026-07-31T18:00Z", entry="2026-07-31T19:00Z",
             exit=START, symbol="B", net="-0.03")
new = dict(decision="2026-08-01T06:00Z", entry="2026-08-01T07:00Z",
           exit="2026-08-02T07:00Z", symbol="C", net="0.05")


class Boundaries(TestCase):
    def test_exit_at_midnight(self):
        r = compare([prior, cross, new], [new])
        self.assertEqual((r["carried"], r["same"], r["tail_net"],
                          r["restart_net"], r["tail_minus_restart"]),
                         (1, 1, "0.02", "0.05", "-0.03"))

    def test_exit_before_midnight(self):
        self.assertEqual(compare([dict(cross, exit="2026-07-31T23:00Z")], [])["tail_net"], "0")

    def test_same_decision_different_outcome(self):
        r = compare([new], [dict(new, net="0.06")])
        self.assertEqual((r["same"], r["tail_minus_restart"]), (1, "-0.01"))

    def test_different_coin(self):
        r = compare([new], [dict(new, symbol="D")])
        self.assertEqual((r["same"], r["full_only"], r["restart_only"]), (0, 1, 1))

    def test_restart_cannot_carry(self):
        with self.assertRaises(ValueError):
            compare([], [cross])

    def test_reject_december_exit(self):
        with self.assertRaises(ValueError):
            compare([dict(new, exit=END)], [])

    def test_missing_inputs(self):
        self.assertFalse(check([], [], [])["passed"])


def rows(filename):
    path = Path(__file__).resolve().parents[3] / "source" / filename
    with path.open(encoding="utf-8-sig", newline="") as src:
        return list(csv.DictReader(src))


if __name__ == "__main__":
    if sys.argv[1:] == ["--ledgers"]:
        result = check(*(rows(name) for name in ("Accounts.csv", "Sales.csv", "Reviews.csv")))
        print(json.dumps(result, indent=2))
        sys.exit(0 if result["passed"] else 1)
    main()
