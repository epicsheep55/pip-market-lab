"""Deterministic checks. No quotes, private data or network access."""
import unittest
from decimal import Decimal as D
from screen_audit import inputs, screen, margin, opening_possible, total, STOP, FRESH, CAP


class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r, cls.c = inputs()

    def test_price_bound(self):
        for limit, cutoff in [("5", ".399"), ("4.75", ".40005")]:
            m = [margin(D(".42"), D(cutoff)+D(".000001")*i, limit) >= 0
                 for i in [-1, 0, 1]]
            self.assertEqual(m, [False, True, True])
        self.assertEqual([opening_possible(D(x), D(".50"))
                          for x in (".424999", ".425", ".425001")], [False, False, True])

    def test_full_precision(self):
        self.assertEqual(screen(self.r[3])["margin"], D(".0003647008"))
        self.assertEqual(screen(self.r[5])["margin"], D("-.0003821498"))
        self.assertEqual(screen(self.r[0])["margin"], D(".0011564348"))

    def test_selection(self):
        for key, denied, pnl in (("current", {"7386"}, "-.3513440638"),
                                 ("tight", {"7386","7003","7436"}, "-.1246529966"),
                                 ("cap", {"7701"}, "-.3398023566")):
            self.assertEqual({r["cycle"] for r in self.r if not screen(r)[key]}, denied)
            self.assertEqual(total([r for r in self.r if screen(r)[key]]), D(pnl))
        self.assertTrue(all(D(r["price_model_net_usd"]) < 0 for r in self.r))
        self.assertEqual(total(self.r), D("-.355802429"))
        self.assertEqual(total([r for r in self.r if screen(r)["tight"]],
                               "locked_deposits_net_usd"), D("-.5076976224"))

    def test_no_lookahead(self):
        for r in self.r:
            changed = dict(r, price_model_net_usd="9", one_pct_worse_usd="7",
                           locked_deposits_net_usd="8", model_trigger="changed",
                           target_first_fraction="0", tight="overridden")
            self.assertEqual(screen(r), screen(changed))
        self.assertIsNone(total(self.r + [dict(self.r[1], price_model_net_usd="")]))

    def test_two_accounts(self):
        self.assertEqual([r["cycle"] for r in self.r if screen(r)["two"] == FRESH], ["7701"])
        self.assertEqual(sum(screen(r)["two"] == STOP for r in self.r), 6)
        self.assertTrue(all(screen(r)["one"] == FRESH for r in self.r))
        self.assertTrue(all(D(r["resized_usdc"]) != D(r["screen_usdc"]) for r in self.r))

    def test_unknowns(self):
        for fields in [dict(current="missing"), dict(two_new_accounts=""),
                       dict(resized_usdc=self.r[0]["screen_usdc"])]:
            with self.assertRaises(ValueError):
                screen(dict(self.r[0], **fields))
        self.assertFalse(screen(dict(self.r[0], current="False"))["tight"])

    def test_stress(self):
        self.assertEqual([r["cycle"] for r in self.r if screen(r)["stress"]], ["7701"])
        for key in ["stress_tight", "stress_cap"]:
            self.assertFalse(any(screen(r)[key] for r in self.r))

    def test_controls(self):
        self.assertTrue(all(D(c["minimum_usdt"]) == 5 > CAP for c in self.c))
        self.assertEqual({c["symbol"] for c in self.c if D(c["bid"]) > D(c["ask"])},
                         {"ENAUSDT", "TAOUSDT"})
        self.assertEqual({c["symbol"] for c in self.c if D(c["modeled_net_pct"]) > 0},
                         {"TAOUSDT"})
        for c in self.c:
            self.assertGreater(c["bid_utc"], c["snapshot_utc"])
            value = CAP * (D(c["bid"]) / D(c["ask"]) * D(".998") - 1)
            self.assertLessEqual(abs(value - D(c["modeled_pnl_on_0_82_usdt"])), D("5e-9"))


if __name__ == "__main__":
    unittest.main()
