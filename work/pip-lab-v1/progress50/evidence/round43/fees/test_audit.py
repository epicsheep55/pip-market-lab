"""Python 3.12 -B -I -S test_audit.py. No external inputs."""
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("window_fees43", Path(__file__).with_name("audit.py"))
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


class FeeComparison(unittest.TestCase):
    def setUp(self):
        self.row = dict(i=132, confirmed=True, covered=True, quote=True, exit_skipped=False,
                        amount=500000, principal=500000, back=482295, fee=30000,
                        threshold=535000, ceiling=3647)

    def test_retained_coverage(self):
        p = audit.proof()
        self.assertEqual((p["rows"], p["measured"], p["excluded"], p["row_index"]), (179,1,178,132))
        self.assertEqual((p["principal"], p["back"], p["recovery_floor"]), (500000,482295,475000))
        self.assertIs(p["live_authority"], False)
        self.assertEqual(p["verified_trades"], 0)
        self.assertEqual(p, json.loads(json.dumps(p, allow_nan=False)))

    def test_recorded_costs(self):
        result = audit.proof()
        r = result["recorded"]
        self.assertEqual((r["fee_per_side"], result["recorded_shortfall"]), (30000,52705))
        self.assertEqual((r["total_charges"], r["required_back"], r["net_return"]), (60000,535000,422295))
        self.assertEqual((r["recovery_margin"], r["net_change"]), (-52705,-77705))
        self.assertFalse(r["meets_recovery"] or r["profitable"])

    def test_zero_charge_does_not_show_profit(self):
        z = audit.proof()["zero_fee"]
        self.assertEqual((z["recovery_margin"], z["net_change"]), (7295,-17705))
        self.assertTrue(z["meets_recovery"])
        self.assertFalse(z["profitable"])

    def test_one_microdollar_each_side(self):
        c = audit.proof()["equal_fee_ceiling"]
        self.assertEqual(c, 3647)
        for fee, expected in ((c,1), (c+1,-1)):
            self.assertEqual(audit._scenario(500000,482295,fee)["recovery_margin"], expected)

    def test_break_even_and_recovery_exact_boundaries(self):
        for back, recovery, gain in ((534999,False,False),(535000,True,False),
                                     (560000,True,False),(560001,True,True)):
            r = audit._scenario(500000,back,30000)
            self.assertEqual((r["meets_recovery"],r["profitable"]), (recovery,gain))

    def test_missing_and_unresolved_excluded(self):
        for k in ("amount","back","principal","threshold","ceiling","fee"):
            for value in (None, False, -1, 0.0, "0"):
                self.assertFalse(audit._complete(dict(self.row, **{k:value})))
        for flag in ("quote", "confirmed", "covered", "exit_skipped"):
            self.assertFalse(audit._complete(dict(self.row, **{flag:not self.row[flag]})))
        self.assertFalse(audit._complete(dict(self.row, amount=750000)))

    def test_contradictory_retained_arithmetic(self):
        for k in ("threshold", "ceiling", "fee"):
            self.assertRaises(ValueError, audit._measure, dict(self.row, **{k:self.row[k]+1}))

    def test_pin_change(self):
        with patch.object(Path, "read_bytes", return_value=b"[]"):
            self.assertRaisesRegex(ValueError, "Changed window summary", audit.proof)


if __name__ == "__main__":
    unittest.main()
