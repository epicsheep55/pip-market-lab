"""Fictional boundary checks for the independent sibling-pair audit."""
import unittest

import audit as a


def sample(h=168, arm=1, native="", sibling=""):
    p = next(j for j, b in enumerate(a.ENDS) if h < b)
    return dict(t=str(a.BASE+3600*h), phase=a.PHASES[p], arm=str(arm), usdc=native, usdt=sibling)


class TestPairs(unittest.TestCase):
    def test_completed_window_only(self):
        masks = bytearray([1]*210)
        masks[168] = 0
        self.assertTrue(a.has_window(masks, 168))
        self.assertFalse(a.has_window(masks, 169))
        self.assertFalse(a.has_window(masks, 167))

    def test_slot_bit_order(self):
        row = dict(active_mask="2049", active_slots="2", slots="12", status="sparse",
                   invalid_slots="0", first_active="0", last_active="55")
        self.assertEqual(a.valid_mask(row), 2049)
        self.assertRaises(ValueError, a.valid_mask, row | {"first_active":"5"})
        self.assertRaises(ValueError, a.valid_mask, row | {"active_slots":"1"})
        self.assertRaises(ValueError, a.valid_mask, row | {"slots":"11"})
        self.assertEqual(a.valid_mask(row | {"status":"invalid", "invalid_slots":"1"}), 0)

    def test_endpoints_and_intervening_hours(self):
        schedule = [1]*220
        schedule[168] = 0
        self.assertIn("timely_full_path", a.timing(schedule, 168, 24, 220))
        schedule[180] = 0
        self.assertIn("timely_intermediate_gap", a.timing(schedule, 168, 24, 220))
        schedule[169] = 4
        self.assertIn("entry_late", a.timing(schedule, 168, 24, 220))
        self.assertNotIn("both_timely", a.timing(schedule, 168, 24, 220))
        schedule[193] = 0
        self.assertIn("exit_absent", a.timing(schedule, 168, 24, 220))

    def test_end_exclusive(self):
        self.assertEqual(a.timing([], 168, 24, 193), ("outside_phase",))
        self.assertIn("within_phase", a.timing([1]*194, 168, 24, 194))

    def test_domains(self):
        self.assertEqual([a.category(c, t) for c, t in (("", ""), ("SOL", "SOL"), ("SOL", ""),
                                                        ("", "RAY"), ("SOL", "RAY"))],
                         ["neither", "same", "usdc_only", "usdt_only", "changed"])

    def test_bad_selection(self):
        choices = bytes(12*len(a.TICKS))
        row = sample()
        for bad in (row | {"usdt":"JUPUSDT"}, row | {"usdc":"SOL"}, row | {"phase":"later"},
                    row | {"arm":"0"}, row | {"t":str(a.BASE)}):
            with self.assertRaises(ValueError):
                a.evaluate(choices, {}, [bad])
        self.assertRaisesRegex(ValueError, "duplicate", a.evaluate, choices, {}, [row, row])
        self.assertRaisesRegex(ValueError, "incomplete", a.evaluate, choices, {}, [row])

    def test_crossed_mark_is_forbidden(self):
        native = bytearray(len(a.TICKS)*12)
        native[0] = a.ASSETS.index("SOL")+1
        masks = {"SOL":bytearray([1]*a.N), "JUP":bytearray([1]*a.N)}
        masks["JUP"][169] = 0
        def rows():
            yield sample(168, 1, "SOL", "JUP")
            for tick in a.TICKS:
                for arm in range(1,13):
                    if (tick, arm) != (168, 1):
                        yield sample(tick, arm)
        r = a.evaluate(native, masks, rows())
        self.assertEqual(r["timings"]["changed_usdc"]["both_timely"], 1)
        self.assertEqual(r["timings"]["changed_usdt"]["entry_absent"], 1)

    def test_score_thresholds(self):
        z = (0.01, 0.02, -0.01, 0.02, 0.01, 0.01, 1.5, 0.54, 0.003, 0.39, -1.75, 0.01, 0)
        self.assertIsNone(a.scores("SOL", z, 0.4, 35)[3])
        self.assertEqual(a.scores("SOL", z, 0.4, 35)[7], 0.01)
        self.assertIsNone(a.scores("SOL", z, 0.4, 36)[7])
        self.assertIsNone(a.scores("SOL", z, 0.4, None)[7])
        self.assertEqual(a.scores("SOL", z, 0.4, 35)[8], 1.75)
        self.assertIsNone(a.scores("SOL", z, 0.4, 35)[10])


if __name__ == "__main__":
    unittest.main()
