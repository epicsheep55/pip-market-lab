"""The two independent paper examples from FLIP12, page 6."""
from __future__ import annotations

import unittest
from dataclasses import replace

from core.models import ROLE_NAMES
from examples.flip12 import Snapshot, replay


class TutorialTest(unittest.TestCase):
    def test_copied_claims_are_two_no_votes(self):
        result = replay()
        d = result.decision
        self.assertTrue(d.approved)
        self.assertEqual((len(d.votes), d.yes, d.vetoes, d.faults), (12, 10, (), ()))
        self.assertIsNone(d.binding)
        self.assertEqual({ROLE_NAMES[v["agent"]] for v in d.votes if v["vote"] == "NO"},
                         {"X Sentiment", "TG Scanner"})
        self.assertEqual((result.cost, result.cash, result.open_units), (400, 9600, 4))

    def test_stale_quote_veto_starts_with_original_cash(self):
        result = replay(Snapshot(exit_age=90))
        d = result.decision
        self.assertFalse(d.approved)
        self.assertEqual(tuple(ROLE_NAMES[v] for v in d.vetoes), ("Risk Gate",))
        reason = next(v["reason"] for v in d.votes if v["agent"] == d.vetoes[0])
        self.assertIn("90s", reason)
        self.assertIn("60s", reason)
        self.assertEqual((result.cost, result.cash, result.open_units), (0, 10000, 0))

    def test_freshness_boundary_and_partial_exit(self):
        self.assertTrue(replay(Snapshot(exit_age=60)).decision.approved)
        for s in (Snapshot(exit_age=61), Snapshot(exit_age=-1), Snapshot(exit_units=3)):
            with self.subTest(snapshot=s):
                self.assertIn("MACRO_CHIEF", replay(s).decision.vetoes)
                self.assertEqual(replay(s).cost, 0)

    def test_fee_charged_once_and_risk_gate_overrides_ten_votes(self):
        s = Snapshot(independent_tg=True, independent_x=True, fee=7)
        result = replay(s)
        self.assertEqual((result.cost, result.cash), (407, 9593))
        blocked = replay(replace(s, loss_allowance=406))
        self.assertEqual(blocked.decision.yes, 10)
        self.assertEqual(blocked.decision.vetoes, ("MACRO_CHIEF",))
        self.assertFalse(blocked.decision.approved)
        self.assertEqual((blocked.cost, blocked.cash), (0, s.cash))
