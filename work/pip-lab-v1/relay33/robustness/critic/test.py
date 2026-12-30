"""Read-only fixed-week challenges for Python 3.12 -B -I -S."""
from datetime import datetime, timedelta
from fractions import Fraction as F
from pathlib import Path
from runpy import run_path
import unittest

M = run_path(str(Path(__file__).with_name("module.py")))
LEFT = datetime.fromisoformat("2026-08-19T02:00Z")
H = timedelta(hours=1)


def fixture(exits):
    rows, cash = [], F(8)
    for x, net in exits:
        cash += F(net)
        rows.append(dict(entry=(LEFT+(x-1)*H).isoformat(), exit=(LEFT+x*H).isoformat(),
                         debit=".5", credit=M["dollars"](F(".5")+F(net)),
                         net=net, settled=M["dollars"](cash)))
    return rows, dict(problem="", outstanding_debit="0", missing="0", unresolved="0",
                       cash=M["dollars"](cash), remaining_cash=M["dollars"](cash), sales=str(len(rows)))


class Boundaries(unittest.TestCase):
    def test_exit_basis_exact_start_included_end_excluded(self):
        rows, account = fixture([(0, ".11"), (168, ".19")])
        result, diag = M["retained"](rows, account, LEFT)
        self.assertEqual(diag, (2,1,1))
        self.assertEqual((result["count"], F(result["net"]), F(result["remaining"])),
                         (1,F(".11"),F("8.19")))

    def test_last_hour_and_signed_loss(self):
        result, _ = M["retained"](*fixture([(-1, ".1"), (167, "-.07")]), LEFT)
        self.assertEqual((result["count"], F(result["remaining"]), F(result["net"])),
                         (1,F("8.1"),F("-.07")))

    def test_unsupported_or_changed_records(self):
        rows, acc = fixture([(1, ".1")])
        for change in (dict(missing="1"), dict(remaining_cash="8.2"), dict(outstanding_debit=".1")):
            with self.assertRaises(ValueError):
                M["retained"](rows, {**acc,**change}, LEFT)

    def test_archive(self):
        results, checks = M["verify"]()
        self.assertEqual(len(results), 8)
        self.assertEqual(sum(r["count"] for r in results.values()), 12)
        for k, r in results.items():
            self.assertEqual(checks[k], (int("|binance|" in k),0,0))
            self.assertEqual(F(r["remaining"]) + F(r["net"]), F(r["cash"]))
            self.assertEqual(F(r["remaining"]) > 8, k.startswith("full|"))


if __name__ == "__main__":
    unittest.main()
