"""Small deterministic edge cases, no historical inputs."""
from pathlib import Path
import sys
from unittest import TestCase, main
sys.path.insert(0, str(Path(__file__).resolve().parent))
import run as r


def fake(sequence, net, opened, closed, symbol="BTCUSDT"):
    return dict(sequence=sequence, sale=closed, entry=opened, symbol=symbol, reason="time",
                lower=net, lower_debit=r.SIZE + 310, lower_credit=r.SIZE + 310 + net,
                sale_month=r.ym(closed), cross_month=int(r.ym(closed) != r.ym(opened)),
                branch="trend", sale_utc=r.utc(closed), decision=opened - r.HR)


class Tape:
    def __init__(self):
        self.rows = {}

    def bar(self, j, t):
        return self.rows.get(t // r.HR, (100., 103., 99., 101., 300., 12., 150.))


class Probe(TestCase):
    def test_hourly_evaluation(self):
        tape = Tape()
        tape.rows[0] = tape.rows[25] = (100., 111., 60., 108., 200., 1., 100.)
        self.assertEqual(r.settle(tape, 0, 0), ("time", 25 * r.HR, 1.))
        tape.rows[6] = (98., 102., 85., 98., 200., 1., 10.)
        self.assertEqual(r.settle(tape, 0, 0), ("stop", 6 * r.HR, .85))
        tape.rows[4] = (80., 90., 72., 88., 300., 4., 111.)
        self.assertEqual(r.settle(tape, 0, 0), ("stop", 4 * r.HR, .80))

    def test_missing_has_no_substitute(self):
        tape = Tape()
        tape.rows[25] = (0.,) * 7
        self.assertEqual(r.settle(tape, 0, 0), ("unpriced", 25 * r.HR, None))
        tape.rows[6] = (0.,) * 7
        self.assertEqual(r.settle(tape, 0, 0), ("unpriced", 6 * r.HR, None))
        tape.rows[1] = (0.,) * 7
        self.assertEqual(r.settle(tape, 0, 0), ("no_entry", r.HR, None))
        with self.assertRaises(ValueError):
            r.sol(tape, 0, 29 * r.HR)

    def test_dynamic_admission(self):
        def v(r6, r24, strength=.2, z=-2.):
            return (0., r6, r24, 0., 0., 0., 0., 0., 0., strength, 0., z)
        self.assertEqual(r.eligibility([v(1, 4), v(1, 4), v(0, 5), v(-1, -1), v(-1, -2)]), (0, "trend"))
        self.assertEqual(r.eligibility([v(-1, 4), v(0, 3), v(-1, -1, .4, -5.), v(0, -4, .25, -3.),
                                        v(-1, -4, .1, -1.75)]), (3, "reversal"))
        self.assertEqual(r.eligibility([None, v(1, 2), v(1, 3), v(1, 4)]), (None, "insufficient"))

    def test_month_boundary_credit(self):
        t = r.stamp("2025-09")
        rows = [fake(1, 1500, t - r.HR, t + 23 * r.HR), fake(2, 0, t + 25 * r.HR, t + 49 * r.HR)]
        a, b = r.monthly(rows, "toy", "lower", r.stamp("2025-08"), r.stamp("2025-10"))
        self.assertEqual((a["sales"], a["net"], a["cost_still_open"]), (0, 0, 620310))
        self.assertEqual((a["settled_at_end"], a["free_cash_end"]), (8000000, 7379690))
        self.assertEqual((b["sales"], b["flat"], b["entries_last_month"], b["free_cash_end"]), (2, 1, 1, 8001500))

    def test_record_drop_and_recovery(self):
        g = [fake(i + 1, v, i * 3 * r.HR, (i + 1) * 3 * r.HR)
             for i, v in enumerate((-300, 600, -100, -500, 610))]
        high = r.drop_details(g, "lower", 0)["largest_amount"]
        self.assertEqual((high["peak_sale_index"], high["trough_sale_index"], high["fall"]), (2, 4, 600))
        self.assertEqual(high["recovered_utc"], r.utc(g[4]["sale"]))
        self.assertIsNone(r.drop_details(g[:1], "lower", 0)["largest_amount"]["recovered_utc"])

    def test_stakes_no_resizing(self):
        self.assertTrue(r.spendable(6262000, 3100))
        self.assertFalse(r.spendable(6261999, 3100))
        a = [fake(i, -600000, i * r.HR, i * r.HR) for i in range(4)]
        result = r.funded(a, "lower", 0)
        self.assertEqual(result["first_block"]["sequence"], 3)
        self.assertIsNone(result["actual_schedule_net"])

    def test_joint_omission_once(self):
        a, b = r.stamp("2025-08"), r.stamp("2025-09")
        rows = [fake(1, 6000, a, a + r.HR), fake(2, 1000, a + 5 * r.HR, a + 6 * r.HR, "ETHUSDT"),
                fake(3, -50, b, b + r.HR), fake(4, -100, b + 5 * r.HR, b + 6 * r.HR, "ETHUSDT")]
        m = r.monthly(rows, "toy", "lower", a, r.stamp("2025-10"))
        details = r.contributions(rows, m, "lower", -10000)
        self.assertEqual(details["best_asset"], "BTCUSDT")
        joint = details["omissions"]["month_or_asset"]
        self.assertEqual((joint["removed_sales"], joint["arithmetic_net"]), (3, -100))
        self.assertTrue(joint["beats_sol"])
        self.assertFalse(joint["survives"])
        self.assertEqual(r.swings(m)["largest_downward"]["difference"], -7150)

    def test_cost_basis(self):
        self.assertEqual(r.before_fixed(1., 0), 0)
        self.assertEqual(r.before_fixed(1., 10) - 620, -1860)
        self.assertEqual(r.before_fixed(1., 20) - 6200, -8678)


if __name__ == "__main__":
    main()
