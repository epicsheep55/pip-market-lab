"""Tests run offline under Python 3.12 -B -I -S. Mutations live in memory only."""
from datetime import date
from decimal import Decimal as D
import json
from pathlib import Path
import runpy
import unittest


HERE = Path(__file__).resolve().parent
v = runpy.run_path(str(HERE/"verify.py"))
Bar, Hold = v["Bar"], v["Hold"]
read, choose, breakout, observe = (v[name] for name in ("read", "choose", "breakout", "observe"))
CAL = (v["SOURCE"]/"calendar.csv").read_bytes()
RAW = (v["SOURCE"]/"spy.csv").read_bytes()
SPY = read(CAL, RAW)
FIRST, SELECTED = date(2026, 12, 21), date(2026, 12, 23)
EARLY, LATE = date(2026, 11, 27), date(2026, 12, 24)
FLAT = Bar(D(100), D(101), D(99), D(100), 11)
SIGNAL = Bar(D(100), D(105), D(98), D(102), 12)
LIVE = Bar(D(102), D(103), D(101), D(102), 10)
WIN = Bar(D(102), D(104), D(101), D(103), 10)
LOSE = Bar(D(102), D(103), D(100), D(101), 10)
BOTH = Bar(D(102), D(104), D(100), D(101), 10)


def witness(trigger=3):
    return {i: FLAT if i < trigger else SIGNAL if i == trigger else LIVE for i in range(78)}


def edit(d):
    return SPY | {d: SPY[d].copy()}


class Challenge(unittest.TestCase):
    def test_source_reproduction_with_two_lookahead_controls(self):
        saved = json.loads((HERE/"Observed.json").read_bytes())
        self.assertEqual(v["audit"](CAL, RAW), saved)
        self.assertTrue(saved["checks"]["withheld_and_replaced_future_unchanged"])
        self.assertEqual(saved["checks"]["withheld_outcome"], "unknown")
        self.assertEqual(saved["checks"]["synthetic_two_touch_outcome"], "stop")

    def test_grid_and_dst_offsets(self):
        self.assertEqual(SPY[date(2026,10,23)][0].o, D("759.885"))
        self.assertEqual(SPY[FIRST][0].o, D("731.46"))
        self.assertEqual({d for d, rows in SPY.items() if len(rows) == 42}, {EARLY, LATE})
        self.assertEqual(sum(len(r) for r in SPY.values()), 3594)
        self.assertRaises(Hold, read, CAL, RAW.replace(b"T13:30:", b"T13:31:", 1))
        self.assertRaises(Hold, read, CAL, RAW.replace(b"T14:30:", b"T13:30:", 1))
        self.assertRaises(Hold, read, CAL, RAW+RAW.splitlines()[1]+b"\n")
        self.assertRaises(Hold, read, CAL, RAW.replace(b"759.885", b"0", 1))
        self.assertRaises(Hold, read, CAL, RAW.replace(b",42769", b",", 1))

    def test_calendar_disagreement_and_missing_whole_session(self):
        self.assertRaises(Hold, read, CAL.replace(b"12-24,09:30,13", b"12-24,09:30,16"), RAW)
        partial = b"\n".join(s for s in CAL.splitlines() if not s.startswith(b"2026-12-22,"))
        self.assertRaises(Hold, read, partial, RAW)
        missing = b"\n".join(s for s in RAW.splitlines() if not s.startswith(b"2026-12-22T"))
        self.assertRaisesRegex(Hold, "2026-12-22 09:30", choose, read(CAL, missing))

    def test_first_early_hole_prevents_reselection(self):
        for d, i in ((FIRST,0), (FIRST,75), (SELECTED,37)):
            changed = edit(d)
            del changed[d][i]
            self.assertRaisesRegex(Hold, "incomplete decision prefix", choose, changed)

    def test_holes_after_prior_trigger_window_omit_training_day_only(self):
        for i in (76, 77):
            changed = edit(FIRST)
            del changed[FIRST][i]
            d, plan, pool = choose(changed)
            self.assertEqual((d, plan["prior_full"]), (SELECTED, 39))
            self.assertNotIn(FIRST, pool)
            self.assertEqual(plan["prior_omissions"][-1]["bars"], 77)

    def test_twenty_previous_full_sessions_required(self):
        d, plan, past = choose(SPY)
        self.assertEqual((d, plan["prior_full"]), (SELECTED, 40))
        self.assertNotIn(EARLY, past)
        self.assertNotIn(date(2026,10,23), past)
        self.assertTrue(all(1 <= (d-p).days <= 59 for p in past))
        truncated = SPY.copy()
        for p in list(past)[:20]:
            del truncated[p]
        self.assertEqual(choose(truncated)[1]["prior_full"], 20)
        del truncated[list(past)[20]]
        self.assertRaisesRegex(Hold, "insufficient pool 19", choose, truncated)

    def test_half_session_cannot_replace_first_signal(self):
        later = date(2026,12,28)
        days = SPY | {SELECTED: witness(78), LATE: dict(list(witness().items())[:42]),
                      later: witness()}
        d, _, previous = choose(days)
        self.assertEqual(d, later)
        self.assertTrue({EARLY, LATE}.isdisjoint(previous))

    def test_strict_first_close_and_no_entry_bar_outcome(self):
        rows = witness(5)
        rows[3] = FLAT._replace(h=D(106), c=D(101))
        rows[4] = FLAT._replace(h=D(106))
        p = breakout(FIRST, rows, 75)
        self.assertEqual((p["slot"], p["entry"], p["stop"], p["target"]), (5,102,100,104))
        self.assertEqual(observe(p, rows)["outcome"], "close")

    def test_1550_allowed_1555_only_in_skill_history_1600_ignored(self):
        rows = witness(75)
        p = breakout(FIRST, rows, 75)
        self.assertEqual(p["close_et"], "15:50")
        rows[77] = BOTH
        self.assertEqual(observe(p, rows)["outcome"], "close")
        rows[76] = WIN
        self.assertEqual(observe(p, rows)["outcome"], "target")
        later = witness(76)
        self.assertIsNone(breakout(FIRST, later, 75))
        prior = v["history"]({FIRST:tuple(later.values())})
        self.assertEqual(prior["zero_followup"], [str(FIRST)])
        self.assertEqual(prior["strict_1550"]["triggered"], 0)

    def test_target_before_stop_requires_separate_bars(self):
        for a, b, expected in ((WIN, LOSE, "target"), (LOSE, WIN, "stop"), (BOTH, WIN, "stop")):
            rows = witness() | {4:a, 5:b}
            result = observe(breakout(FIRST, rows, 75), rows)
            self.assertEqual(result["outcome"], expected)
            self.assertEqual(result["both_touched"], a == BOTH)

    def test_post_signal_gap_cannot_select_another_date(self):
        changed = edit(SELECTED)
        del changed[SELECTED][39]
        d, p, _ = choose(changed)
        self.assertEqual(d, SELECTED)
        self.assertEqual(observe(p, changed[d])["outcome"], "unknown")
        rows = witness() | {4: WIN}
        del rows[5]
        result = observe(breakout(FIRST, rows, 75), rows)
        self.assertEqual(result["outcome"], "target")
        self.assertEqual(result["missing_starts_et"], ["09:55"])

    def test_ties_and_actual_final_bar(self):
        d, p, past = choose(SPY)
        self.assertEqual((p["raw_entry"],p["entry"],p["decimal_half_even"],p["decimal_half_up"]),
                         ("731.685",731.68,731.68,731.69))
        self.assertEqual((p["or_high"],p["or_low"],p["stop"],p["target"]),
                         ("731.55","726.94",729.24,734.12))
        cases = v["history"](past)["rounding_cases"]
        self.assertEqual([e["date"] for e in cases if e["decimal_half_even"] != e["entry"]],
                         ["2026-11-04","2026-12-18"])
        self.assertEqual(min(SPY[d][i].l for i in range(39,76)), D("731.16"))
        self.assertEqual(max(SPY[d][i].h for i in range(39,76)), D("733.81"))
        self.assertEqual(observe(p, SPY[d])["first_bar_close_et"], "15:55")
        self.assertEqual(observe(p, SPY[d])["outcome"], "target")
        self.assertFalse(observe(p, SPY[d])["both_touched"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
