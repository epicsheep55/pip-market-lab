"""A new DEX signal can reopen research. It cannot authorize a trade."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch

from agents.market import accumulation_signal, volume_signal
from core.voting_engine import VotingEngine
from data import feeds
from data.review_memory import load_history, remember
from tests.test_actionable_rank import NOW, pool
from tests.test_migration import MINT, POOL
from tests.test_scout_review import refusal


def snapshot(at=NOW, **changes):
    return pool(20, **(dict(mint=MINT, pair=POOL, dex_id="pumpswap", age_minutes=45,
                            observed_at=at, audit_at=at, contract_safe=True,
                            mint_disabled=True, freeze_disabled=True,
                            lp_locked_pct=100, top10_pct=25, largest_pct=4) | changes))


def declined(at, *, reason="other", **changes):
    return refusal(snapshot(at, **changes), at, reason)


def repeated(**changes):
    memory = {}
    for t in (NOW-60, NOW-30):
        remember(memory, declined(t, **changes), t)
    return memory


KEY = MINT, POOL
OTHERS = [pool(i, age_minutes=30, volume_median_5m=1_499) for i in range(1, 6)]


def rotate(memory, c, due=(), *, n=3):
    return feeds._rotate([*OTHERS, c], n, memory, due, NOW, funded_search=True)


class SignalRecovery(TestCase):
    def setUp(self):
        self.enterContext(patch.object(feeds, "time", SimpleNamespace(time=lambda: NOW)))

    def test_same_pool_count_surge_or_third_window_reopens_only_research(self):
        c = snapshot()
        issuer = OTHERS[-1]
        due = ((issuer.mint, issuer.pair),)
        for old in (dict(buys_5m=12), dict(buys_5m=18, sells_5m=2),
                    dict(buys_5m=10, sells_5m=9), dict(volume_5m=1499.99),
                    dict(volume_median_5m=1000.01),
                    dict(volume_median_5m=None, volume_windows=2)):
            with self.subTest(old=old):
                memory = repeated(**old)
                self.assertTrue(memory[KEY].flow_shortfall)
                # An unchanged price, depth and nearly identical turnover
                # would ordinarily hold the slot until the soft delay expires.
                self.assertEqual(memory[KEY].penalty(c, NOW), 1)
                eligible, count = rotate(memory, c, due)
                self.assertEqual(count, 0)
                selected = feeds._shortlist(eligible, 3, 2, {}, rechecks=due, funded_search=True)
                self.assertEqual(len(selected), 3)
                self.assertIs(selected[0], c)
                self.assertIs(selected[1], issuer)
                self.assertFalse(volume_signal(c))
                self.assertFalse(accumulation_signal(c))
                self.assertIsNone(c.flow_at)
                self.assertFalse(c.quote_full)

    def test_another_no_on_the_qualifying_setup_restores_the_delay(self):
        memory = repeated(buys_5m=12)
        c = snapshot()
        self.assertIn(c, rotate(memory, c)[0])
        remember(memory, declined(NOW), NOW)
        self.assertFalse(memory[KEY].flow_shortfall)
        fresh = snapshot(NOW+30)
        remaining, count = feeds._rotate([*OTHERS, fresh], 3, memory, (), NOW+30,
                                        funded_search=True)
        self.assertNotIn(fresh, remaining)
        self.assertEqual(count, 1)

    def test_missing_broken_or_already_passing_previous_measurements_do_not_reopen(self):
        c = snapshot()
        for old in ({}, dict(change_5m=-2), dict(buys_5m=None), dict(buys_5m=False),
                    dict(sells_5m=-1), dict(volume_windows=None), dict(volume_windows=12),
                    dict(volume_windows=False), dict(volume_windows=1),
                    dict(volume_median_5m=None), dict(volume_median_5m=float("nan")),
                    dict(volume_median_5m=0), dict(volume_median_5m=True)):
            with self.subTest(old=old):
                memory = repeated(**old)
                self.assertFalse(memory[KEY].flow_shortfall)
                self.assertNotIn(c, rotate(memory, c)[0])

    def test_no_recovery_on_duplicate_older_unmeasured_or_nonactionable_quote(self):
        memory = repeated(buys_5m=12)
        for changes in (dict(observed_at=NOW-30), dict(observed_at=NOW-45),
                        dict(volume_windows=2, volume_median_5m=None), dict(buys_5m=12),
                        dict(buys_5m=17, sells_5m=2), dict(volume_median_5m=1000.01),
                        dict(change_5m=-.01), dict(change_5m=25.01),
                        dict(change_5m=None), dict(age_minutes=19.99)):
            with self.subTest(changes=changes):
                c = snapshot(**changes)
                self.assertNotIn(c, rotate(memory, c)[0])
        self.assertNotIn(snapshot(), rotate(memory, snapshot(), n=2)[0])

    def test_hard_rejections_contract_flags_and_migration_failures_keep_their_delay(self):
        c = snapshot()
        for old in (dict(reason="concentrated"), dict(mint_disabled=False),
                    dict(freeze_disabled=False), dict(contract_safe=False),
                    dict(lp_locked_pct=60), dict(dev_dumps=1), dict(dev_rugs=1),
                    dict(audit_at=None), dict(migration_verified=False)):
            with self.subTest(old=old):
                memory = repeated(buys_5m=12, **old)
                self.assertFalse(memory[KEY].flow_shortfall)
                self.assertNotIn(c, rotate(memory, c)[0])

    def test_reopening_cannot_displace_an_explicit_route_or_creator_delay(self):
        for reason in ("ownership or lock", "creator risk or limit",
                       "unsupported path", "entry impact"):
            with self.subTest(reason=reason):
                memory = repeated(buys_5m=12)
                memory[KEY] = replace(memory[KEY], reason=reason)
                self.assertNotIn(snapshot(), rotate(memory, snapshot())[0])

    def test_fresh_total_must_meet_the_activity_minimum(self):
        memory = repeated(volume_5m=999, volume_median_5m=500)
        inactive = snapshot(volume_5m=999.5, volume_median_5m=500)
        # The raw pool list also contains inactive markets for exploration.
        # Only the final shortlist consumes inspection slots.
        research = rotate(memory, inactive)[0]
        self.assertFalse(feeds._flow_lead(inactive, NOW))
        self.assertNotIn(inactive, feeds._shortlist(research, 3, 2, {}, funded_search=True))
        active = replace(inactive, volume_5m=1000)
        research = rotate(memory, active)[0]
        self.assertIs(feeds._shortlist(research, 3, 2, {}, funded_search=True)[0], active)

    def test_wrong_pump_pool_or_unreadable_history_cannot_trigger_a_retry(self):
        wrong = OTHERS[0].pair
        memory = repeated(buys_5m=12, pair=wrong)
        c = snapshot(pair=wrong)
        self.assertTrue(feeds._flow_lead(c, NOW))
        self.assertFalse(feeds._entry_hint(c, NOW))
        self.assertNotIn(c, rotate(memory, c)[0])
        broken = {}
        for t in (NOW-60, NOW-30):
            row = declined(t, buys_5m=12)
            row["evidence"].pop("symbol")
            remember(broken, row, t)
        self.assertFalse(broken[KEY].flow_shortfall)
        self.assertNotIn(snapshot(), rotate(broken, snapshot())[0])

    def test_recovery_survives_rotation_without_recording_a_second_vote(self):
        rows = [declined(t, buys_5m=12) for t in (NOW-60, NOW-30)]
        with TemporaryDirectory() as folder:
            path = Path(folder) / "decisions.jsonl"
            prior = path.with_suffix(".1.jsonl")
            for dest, row in zip((prior, path), rows):
                dest.write_text(json.dumps(row)+"\n", encoding="utf8")
            memory = load_history(path, NOW)
            c = snapshot()
            self.assertIn(c, rotate(memory, c)[0])
            self.assertEqual([json.loads(p.read_text(encoding="utf8")) for p in (prior, path)],
                             json.loads(json.dumps(rows)))
            self.assertEqual(memory, repeated(buys_5m=12))


class NewBallot(IsolatedAsyncioTestCase):
    async def test_untouched_live_candidate_still_requires_fresh_independent_evidence(self):
        c = snapshot()
        before = repeated(buys_5m=12)
        self.assertIn(c, rotate(before, c)[0])
        decision, _ = await VotingEngine().evaluate(
            c, {"equity": 10, "cash": 10, "positions": []}, NOW)
        self.assertEqual(len(decision.votes), 12)
        self.assertFalse(decision.approved)
        self.assertFalse(decision.faults)
        self.assertIn("RUG_GUARD", decision.vetoes)
        self.assertIn("MACRO_CHIEF", decision.vetoes)
        self.assertFalse(any(v["vote"] == "YES" for v in decision.votes
                             if v["agent"] in ("WHALE_TRACKER", "VOLUME_ANALYST")))
