"""Offline ledger tests with explicit UTC timestamps and synthetic quotes."""
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from core.models import AGENTS, MAX_AGE, Candidate, Decision, Plan
from core.portfolio import ExitRules, Portfolio

NOW = 1_800_000_000
ZERO_COST = Plan(1, 0, 0, 0)


def token(mint="A", price=1.0, now=NOW):
    return Candidate(mint, mint, price, now, source="mock", audit_at=now, macro_at=now)


def approval(*no):
    votes = tuple({"agent": name, "vote": "NO" if name in no else "YES",
                   "confidence": 90, "reason": "Synthetic case"} for name in AGENTS)
    return Decision(votes, len(AGENTS) - len(no), (), True)


class PortfolioTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "paper.json"
        self.p = Portfolio(self.path, "mock")
        self.quotes = dict.fromkeys("ABCD", 1.0)
        self.p.mark(self.quotes, NOW, NOW)

    def buy(self, mint="A", plan=ZERO_COST):
        accepted, reason = self.p.enter(token(mint), plan, approval(), NOW)
        self.assertTrue(accepted, reason)

    def test_profit_tier_uses_proceeds_after_full_partial_sale_fee(self):
        self.buy(plan=Plan(1, 0, .02, 0))
        self.p.mark({"A": 1.25}, NOW+1, NOW+1)
        self.assertEqual(self.p.snapshot()["positions"][0]["tier"], 0)
        self.p.mark({"A": 1.27}, NOW+2, NOW+2)
        self.assertEqual(self.p.snapshot()["positions"][0]["tier"], 1)
        self.assertEqual(self.p.snapshot()["history"][-1]["pnl"], .10)

    def test_exact_ten_non_veto(self):
        decision = approval("WHALE_TRACKER", "X_SENTIMENT")
        self.assertTrue(self.p.enter(token(), ZERO_COST, decision, NOW)[0])
        self.assertEqual(self.p.snapshot()["cash"], 9)

    def test_decision_forgery_cannot_bypass_controls(self):
        ok = approval()
        bad = [approval("RUG_GUARD"), approval("MACRO_CHIEF"),
               approval("TG_SCANNER", "DEV_WATCHER", "VOLUME_ANALYST"),
               replace(ok, yes=11), replace(ok, approved=False), replace(ok, faults=("timeout",)),
               replace(ok, vetoes=("MACRO_CHIEF",)), replace(ok, votes=ok.votes[:-1]),
               replace(ok, votes=ok.votes[:-1] + (ok.votes[0],)),
               replace(ok, votes=ok.votes[:-1] + (dict(ok.votes[-1], confidence=True),))]
        for decision in bad:
            self.assertFalse(self.p.enter(token(), ZERO_COST, decision, NOW)[0])
        self.assertEqual(self.p.held(), [])
        self.assertEqual(self.p.snapshot()["cash"], 10)

    def test_gross_caps_and_invalid_costs(self):
        for field, vals in {"amount": [0, .49, .501, 1.01, 10, float("nan")],
                            "gas_usd": [-1, 2, float("inf")], "fee_pct": [-1, True],
                            "slippage_pct": [None, -1, 1.01, float("nan")]}.items():
            for value in vals:
                plan = replace(ZERO_COST, **{field: value})
                self.assertFalse(self.p.enter(token(), plan, approval(), NOW)[0])
        self.assertFalse(self.p.enter(token(), Plan(.50, .5), approval(), NOW)[0])
        self.buy(plan=Plan(.50, .5, .003))
        snap = self.p.snapshot()
        self.assertEqual(snap["cash"], 9.50)
        self.assertLess(snap["equity"], 10)
        self.assertLess(snap["positions"][0]["qty"], .50)
        self.assertFalse(self.p.enter(token("B"), ZERO_COST, approval(), NOW)[0])
        self.buy("B", Plan(.80, .1, .003))

    def test_max_three_duplicate_and_no_margin(self):
        self.buy()
        self.assertFalse(self.p.enter(token(), ZERO_COST, approval(), NOW)[0])
        self.buy("B")
        self.buy("C")
        self.assertFalse(self.p.enter(token("D"), ZERO_COST, approval(), NOW)[0])
        self.assertEqual(self.p.held(), ["A", "B", "C"])
        self.assertEqual(self.p.snapshot()["cash"], 7)

    def test_optimistic_cost_claim_cannot_bypass_pool_depth(self):
        shallow = replace(token(), liquidity_usd=.10)
        before = self.p.snapshot()
        ok, reason = self.p.enter(shallow, ZERO_COST, approval(), NOW)
        self.assertFalse(ok)
        self.assertIn("5%", reason)
        self.assertEqual(self.p.snapshot(), before)

    def test_validated_quote_and_market_data(self):
        for key, vals in {
            "observed_at": [None, NOW + 1, NOW - MAX_AGE - 1],
            "audit_at": [None, NOW - 601], "macro_at": [None, NOW + 1, NOW - 601],
            "price": [2.0, 0, -1, True, None, float("nan"), float("inf")],
            "source": ["live"], "mint": ["unknown", ""]
        }.items():
            for val in vals:
                self.assertFalse(self.p.enter(replace(token(), **{key: val}), ZERO_COST,
                                              approval(), NOW)[0], (key, val))
        self.assertFalse(Portfolio(None, "mock").enter(token(), ZERO_COST, approval(), NOW)[0])
        for at in (None, NOW - MAX_AGE - 1, NOW + 1):
            self.p.mark(self.quotes, NOW, at)
            self.assertFalse(self.p.enter(token(), ZERO_COST, approval(), NOW)[0])

    def test_stale_positions_keep_last_mark_never_fill(self):
        self.buy()
        for quote in [None, -1, 0, True, "1", float("nan"), float("inf")]:
            self.p.mark({"A": quote, "B": 1}, NOW + 1, NOW + 1)
            self.assertEqual(self.p.snapshot()["stale"], ["A"])
            self.assertEqual(self.p.snapshot()["equity"], 10)
            self.assertFalse(self.p.enter(token("B"), ZERO_COST, approval(), NOW + 1)[0])
        self.p.mark({"A": .1}, NOW + 2, NOW - 1)  # Out-of-order but within MAX_AGE.
        self.assertEqual(self.p.held(), ["A"])
        self.p.mark({"A": .1}, NOW + 3, NOW + 3)
        self.assertEqual(self.p.held(), [])
        self.assertEqual(self.p.snapshot()["realized"], -.90)

    def test_stop_and_cooldown_survive_restart(self):
        self.buy()
        self.p.mark({"A": .86}, NOW + 1, NOW + 1)
        self.assertEqual(self.p.held(), ["A"])
        self.p.mark({"A": .85}, NOW + 2, NOW + 2)
        snap = self.p.snapshot()
        self.assertEqual(snap["history"][-1]["action"], "HARD_STOP")
        self.assertEqual(snap["realized"], -.15)
        self.assertEqual(snap["cash"], 9.85)
        self.assertFalse(self.p.enter(token(price=.85), Plan(.95, .1), approval(), NOW + 2)[0])
        self.p = Portfolio(self.path, "mock")
        self.p.mark(self.quotes, NOW + 3, NOW + 3)
        self.assertFalse(self.p.enter(token(), Plan(.95, .1), approval(), NOW + 3)[0])
        self.p.mark(self.quotes, NOW + 302, NOW + 302)
        self.assertTrue(self.p.enter(token(now=NOW + 302), Plan(.95, .1), approval(), NOW + 302)[0])

    def test_net_stop_includes_both_sides_of_costs(self):
        self.buy(plan=Plan(1, .1))
        self.p.mark({"A": .87}, NOW + 1, NOW + 1)
        snap = self.p.snapshot()
        self.assertEqual(snap["history"][-1]["action"], "HARD_STOP")
        self.assertLessEqual(snap["realized"], -.15)
        self.assertEqual(snap["cash"], 10 + snap["realized"])

    def test_repeating_quantity_never_sheds_an_extra_cent(self):
        self.p.mark({"A": 19.0}, NOW, NOW)
        self.assertTrue(self.p.enter(token(price=19.0), ZERO_COST, approval(), NOW)[0])
        self.assertEqual(self.p.snapshot()["equity"], 10)
        self.p.mark({"A": 22.8}, NOW + 1, NOW + 1)
        self.assertEqual(self.p.snapshot()["realized"], .10)
        self.assertEqual(self.p.snapshot()["equity"], 10.20)

    def test_tiny_token_prices_and_odd_cent_basis_reconcile(self):
        price = 0.0000000019
        self.p.mark({"A": price}, NOW, NOW)
        self.assertTrue(self.p.enter(token(price=price), Plan(.51, .5, .003), approval(), NOW)[0])
        for i, quote in enumerate([0.0000000038, 0.0000000030], 1):
            self.p.mark({"A": quote}, NOW+i, NOW+i)
        state = Portfolio(self.path, "mock").snapshot()
        self.assertFalse(state["positions"])
        self.assertAlmostEqual(10 + state["realized"], state["cash"])
        self.assertAlmostEqual(sum(h["pnl"] for h in state["history"]), state["realized"])

    def test_tiers_high_water_mark_and_exact_pnl(self):
        self.buy()
        self.p.mark({"A": 1.2}, NOW + 1, NOW + 1)
        self.p.mark({"A": 1.2}, NOW + 2, NOW + 2)
        s = self.p.snapshot()
        self.assertEqual((s["realized"], s["unrealized"], s["equity"]), (.10, .10, 10.20))
        self.assertEqual(s["positions"][0]["qty"], .50)
        self.p.mark({"A": 1.4}, NOW + 3, NOW + 3)
        s = self.p.snapshot()
        self.assertEqual((s["realized"], s["unrealized"], s["equity"]), (.20, .10, 10.30))
        self.assertEqual(s["positions"][0]["qty"], .25)
        self.p = Portfolio(self.path, "mock")
        self.assertEqual(self.p.snapshot()["stale"], ["A"])
        self.p.mark({"A": 1.26}, NOW + 4, NOW + 4)
        s = self.p.snapshot()
        self.assertEqual([e["action"] for e in s["history"]],
                         ["BUY", "TP1", "TP2", "TRAILING_STOP"])
        # A final quarter of the position at $1.26 pays $0.315 gross.
        # The paper ledger conservatively truncates it to $0.31.
        self.assertEqual((s["realized"], s["unrealized"], s["equity"]), (.26, 0, 10.26))
        self.assertEqual(s["equity_curve"][-1]["realized"], .26)

    def test_gap_over_both_targets_and_custom_exit_rules(self):
        self.p = Portfolio(None, "mock", rules=ExitRules(.10, .15, .05))
        self.p.mark(self.quotes, NOW, NOW)
        self.buy()
        self.p.mark({"A": 1.16}, NOW + 1, NOW + 1)
        self.assertEqual(self.p.snapshot()["positions"][0]["tier"], 2)
        self.p.mark({"A": 1.10}, NOW + 2, NOW + 2)
        self.assertEqual(self.p.held(), [])

    def test_exact_breaker_floor_does_not_halt(self):
        self.buy()
        self.buy("B")
        self.p.mark({"A": .25, "B": .25}, NOW + 1, NOW + 1)
        s = self.p.snapshot()
        self.assertEqual(s["equity"], 8.50)
        self.assertEqual(s["halt_until"], 0)
        self.assertEqual(self.p.held(), [])

    def test_strict_full_24h_halt_survives_restart(self):
        self.buy()
        self.buy("B")
        t = NOW + 1
        self.p.mark({"A": .24, "B": .25}, t, t)
        self.assertEqual(self.p.held(), ["A", "B"])
        self.assertEqual(self.p.snapshot()["halt_until"], t + 86400)
        self.p = Portfolio(self.path, "mock")
        t += 86399
        quotes = {"A": 1.5, "B": .8, "C": 1}
        self.p.mark(quotes, t, t)
        self.assertFalse(self.p.enter(token("C", now=t), Plan(.75, .1, .003), approval(), t)[0])
        self.assertEqual(len(self.p.snapshot()["history"]), 2)
        self.p.mark(quotes, t + 1, t + 1)
        self.assertEqual(self.p.snapshot()["halt_until"], 0)
        self.assertEqual(self.p.held(), ["A"])
        self.assertEqual(self.p.snapshot()["positions"][0]["tier"], 2)

    def test_below_threshold_at_expiry_rechecks_for_another_day(self):
        self.buy()
        self.buy("B")
        for t in (NOW + 1, NOW + 86401):
            self.p.mark({"A": .1, "B": .1}, t, t)
            self.assertEqual(self.p.snapshot()["halt_until"], t + 86400)

    def test_file_isolation_and_corruption_fail_closed(self):
        with self.assertRaises(ValueError):
            Portfolio(self.path, "live")
        raw = json.loads(self.path.read_text())
        raw["cash"] = "5000"
        self.path.write_text(json.dumps(raw))
        with self.assertRaises(ValueError):
            Portfolio(self.path, "mock")
        self.path.write_text("{")
        with self.assertRaises(ValueError):
            Portfolio(self.path, "mock")

    def test_atomic_failure_does_not_commit_partial_fill(self):
        old = self.path.read_bytes()
        with patch("core.portfolio.os.replace", side_effect=OSError("Write failed")):
            with self.assertRaises(OSError):
                self.p.enter(token(), ZERO_COST, approval(), NOW)
        self.assertEqual(old, self.path.read_bytes())
        self.assertEqual(self.p.held(), [])
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])


if __name__ == "__main__":
    unittest.main()
