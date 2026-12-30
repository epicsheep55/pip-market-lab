"""Only synthetic public reviews. The queue must never issue its own vote."""
from __future__ import annotations

from dataclasses import asdict, replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase, TestCase

from core.evidence_status import describe
from core.models import AGENTS, Candidate
from core.opportunities import trigger
from core.voting_engine import VotingEngine
from data.feeds import _rotate
from data.review_memory import CREATOR_SECONDS, ROUTE_SECONDS, load_history, remember
from tests.test_quorum_path import BOOK, token
from tests.test_scout_review import T, coin, refusal

BRIDGE = "entry unsupported SOL bridge"
IMPACT = "Impact 1.04% exceeds the 1% cap on entry · exit quote skipped"
RISK = "2/2 prior RugCheck reports, unresolved project risk"
CAP = "review limit reached at 240 successful transactions"
LOW = "2/2 prior RugCheck reports, prior liquidity flagged high risk"


def sample(at=T, **kw) -> Candidate:
    fields = dict(price=1., volume_5m=20_000, liquidity_usd=80_000,
                  closes=(1.02, 1.01, 1.), change_5m=1.)
    return coin(0, t=at, **(fields | kw))


def decline(at=T, *, dev="creator signature check pending", quote=BRIDGE,
            chart="Outside momentum range", positive=(), negative=(), **kw):
    c = sample(at, dev_status=dev, dev_at=None, dev_prior_launches=None,
               quote_status=quote, quote_full=False, **kw)
    record = refusal(c, at, "other")
    yes = {"VOLUME_ANALYST", "POSITION_SIZER", "RUG_GUARD", "MIGRATION"}
    yes.update(positive)
    yes.difference_update(negative)
    record.update(yes=len(yes), reference_only=False, sniper_trigger=chart, dev_status=dev,
                  quote_status=quote, votes=[{"agent": k, "vote": "YES" if k in yes else "NO"}
                                             for k in AGENTS])
    return record


def reviewed(*rows):
    history = {}
    for row in rows:
        remember(history, row, row["at"])
    return history


def repeats(**kw):
    return reviewed(decline(T-30, **kw), decline(T, **kw))


C = sample()
KEY = C.mint, C.pair


class RoutingMemoryTests(TestCase):
    def test_same_creator_warning_persists_while_jumps_still_fail_the_chart(self):
        first = decline(T-30, creator="issuer", dev=LOW, change_5m=52.)
        second = decline(T, creator="issuer", dev=LOW, price=1.4, change_5m=86.)
        # Independent quote timestamps can predate a previous final ballot.
        first["evidence"]["observed_at"] = T-59
        second["evidence"]["observed_at"] = T-31
        hint = reviewed(first, second)[KEY]
        self.assertTrue(hint.off_band)
        self.assertFalse(hint.repeated)
        for change in (25.01, -1., -50.):
            for issuer in ("", "issuer"):
                self.assertTrue(hint.penalty(sample(T+30, price=2., creator=issuer, change_5m=change), T+30))
        for changes in (dict(change_5m=None), dict(change_5m=25.), dict(change_5m=0.),
                        dict(change_5m=-1.,creator="different"),dict(change_5m=90.,quote_mint="other")):
            self.assertFalse(hint.penalty(sample(T+30, price=2., **({"creator": ""} | changes)), T+30))
        self.assertFalse(hint.penalty(sample(T+91, price=2., creator="", change_5m=31.), T+91))

    def test_duplicate_or_unrelated_creator_warning_cannot_start_a_hold(self):
        first = decline(T-30, creator="issuer", dev=LOW, change_5m=-8.)
        for updates in (dict(creator="other"), dict(creator=""), dict(dev=CAP),
                        dict(change_5m=2.), dict(chart="Below recent average")):
            second = decline(T, **(dict(creator="issuer", dev=LOW, price=1.4, change_5m=55.) | updates))
            self.assertFalse(reviewed(first, second)[KEY].off_band)
        second = decline(T, creator="issuer", dev=LOW, price=1.4, change_5m=-19.)
        second["evidence"]["observed_at"] = T-30
        self.assertFalse(reviewed(first, second)[KEY].off_band)

    def test_two_fresh_failed_charts_with_exact_creator_limits_or_risk(self):
        from data.issuer_status import OFF_CURVE, PUMP_SHARING
        risks = (RISK, CAP, LOW, OFF_CURVE, PUMP_SHARING, "prior liquidity flagged high risk",
                 "review limit reached at 999 signatures, earlier history unknown",
                 "1/1 prior RugCheck reports, unresolved project risk")
        for dev in risks:
            with self.subTest(dev=dev):
                first = decline(T-30, dev=dev, quote="Quote deferred", negative=("VOLUME_ANALYST",))
                old = reviewed(first)[KEY]
                self.assertFalse(old.repeated)
                self.assertEqual(old.penalty(C,T), 0)
                # Even if volume now passes and the route response changes,
                # Dev Check, Smart Money and the failed chart leave at most nine.
                hint = reviewed(first, decline(T,dev=dev,quote=IMPACT))[KEY]
                self.assertTrue(hint.repeated)
                self.assertEqual(hint.penalty(sample(T+CREATOR_SECONDS), T+CREATOR_SECONDS), 1)
                self.assertEqual(hint.penalty(sample(T+CREATOR_SECONDS+1), T+CREATOR_SECONDS+1), 0)

    def test_route_and_impact_holds_only_last_one_normal_skipped_round(self):
        for quote in (BRIDGE, "exit unsupported intermediate asset", "exit route misses audited pool",
                      IMPACT, "Impact 1.000001% exceeds the 1% cap on entry · exit quote skipped"):
            with self.subTest(quote=quote):
                hint = repeats(quote=quote)[KEY]
                self.assertEqual(hint.penalty(sample(T+30), T+30), 1)
                self.assertEqual(hint.penalty(sample(T+ROUTE_SECONDS+1), T+ROUTE_SECONDS+1), 0)
                for changed in (dict(price=1.01), dict(price=.99), dict(volume_5m=23_001),
                                dict(volume_5m=16_999), dict(liquidity_usd=88_001)):
                    self.assertEqual(hint.penalty(sample(T+30,**changed), T+30), 0)

    def test_recovered_chart_and_meaningful_market_moves_immediately_wake_research(self):
        for hint in (repeats(dev=LOW)[KEY], repeats(quote=BRIDGE)[KEY], repeats(quote=IMPACT)[KEY]):
            for changes in (dict(price=1.05), dict(price=.95), dict(volume_5m=25_000),
                            dict(volume_5m=15_000), dict(liquidity_usd=96_000),
                            dict(liquidity_usd=64_000), dict(closes=(.98,.99,1.)), dict(dex_id="other")):
                with self.subTest(reason=hint.reason, changes=changes):
                    self.assertEqual(hint.penalty(sample(T+30,**changes), T+30), 0)

    def test_changed_or_duplicate_snapshot_cannot_establish_a_second_refusal(self):
        for changes in (dict(price=1.08), dict(volume_5m=28_000), dict(liquidity_usd=140_000)):
            h = reviewed(decline(T-30, dev=CAP), decline(T, dev=CAP, **changes))
            self.assertFalse(h[KEY].repeated)
        same = decline(T)
        same["evidence"]["observed_at"] = T-30
        self.assertFalse(reviewed(decline(T-30), same)[KEY].repeated)
        self.assertFalse(reviewed(decline(T-30, quote=IMPACT), decline(T, quote=BRIDGE))[KEY].repeated)

    def test_a_bad_route_alone_must_never_cost_four_independent_approvals(self):
        for changes in (dict(positive=("WHALE_TRACKER",)), dict(positive=("DEV_WATCHER",)),
                        dict(positive=("SNIPER_EXEC",)), dict(chart="Entry trigger met"),
                        dict(chart="Need recent closes"), dict(chart="Invalid price history"),
                        dict(chart=None), dict(negative=("POSITION_SIZER",)),
                        dict(positive=("LIQUIDITY_WARDEN",)), dict(positive=("EXIT_MANAGER",))):
            with self.subTest(changes=changes):
                self.assertEqual(repeats(**changes), {})

    def test_status_identifiers_are_exact_and_transient_or_unknown_issues_do_not_qualify(self):
        for quote in ("Impact 1.00% exceeds the 1% cap on entry · exit quote skipped",
                      "Impact 101.00% exceeds the 1% cap on entry · exit quote skipped",
                      "Impact nan% exceeds the 1% cap on entry · exit quote skipped",
                      "exit unsupported SOL bridge extra", "entry quote timed out", "entry malformed quote",
                      "entry on cooldown", "Quote skipped after a failed safety check"):
            with self.subTest(quote=quote):
                self.assertFalse(repeats(quote=quote))
        for dev in ("1/2 prior RugCheck reports, unresolved project risk",
                    "creator signature check pending", "creator transactions verified 10/50",
                    "unresolved project risk elsewhere", "2/2 prior RugCheck reports, prior report interrupted"):
            with self.subTest(dev=dev):
                self.assertFalse(repeats(dev=dev, quote="entry quote timed out"))

    def test_faults_approvals_near_misses_and_stale_records_clear_older_holds(self):
        history = repeats(quote=BRIDGE)
        for override in (dict(approved=True), dict(entered=True), dict(event="other"),
                         dict(votes=[]), dict(yes=7), dict(faults=["error"]), dict(reference_only=True),
                         dict(quote_status="different"), dict(vetoes=[]), dict(sniper_trigger=[])):
            copy = dict(history)
            remember(copy, decline(T+30) | override, T+30)
            self.assertEqual(copy,{})
        near = decline(T+30, dev=RISK, positive=("LIQUIDITY_WARDEN","MACRO_CHIEF","EXIT_MANAGER"))
        near.update(vetoes=[])
        changed = decline(T+30)
        changed["evidence"]["quote_full"] = True
        for row in (near, changed):
            copy = dict(history)
            remember(copy,row,T+30)
            self.assertFalse(copy)
        stale = decline(T+30)
        stale["evidence"]["observed_at"] = T-120
        remember(history,stale,T+30)
        self.assertFalse(history)

    def test_rotation_retains_an_issuer_retry_and_never_makes_up_a_pool(self):
        history = repeats(dev=LOW)
        pool = [C, coin(1), coin(2), coin(3)]
        offered,n = _rotate(pool,3,history,(),T+5)
        self.assertEqual((offered,n), (pool[1:],1))
        self.assertEqual(_rotate(pool,3,history,(KEY,),T+5),(pool,0))
        self.assertEqual(_rotate(pool[:1],3,history,(),T+5),(pool[:1],0))
        other = replace(C,pair="new")
        self.assertIn(other, _rotate([other,*pool[1:]],3,history,(),T+5)[0])

    def test_only_scheduling_hints_survive_restart(self):
        rows = [decline(T-30,dev=LOW),decline(T,dev=LOW)]
        before = json.dumps(rows)
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"decisions.jsonl"
            path.write_text("\n".join(json.dumps(r) for r in rows),encoding="utf-8")
            self.assertEqual(load_history(path,T),reviewed(*rows))
            self.assertEqual(load_history(path,T+700),{})
        self.assertEqual(before,json.dumps(rows))


class RecentRefusals(IsolatedAsyncioTestCase):
    async def test_actual_ballots_and_coverage_have_the_same_unchanged_refusal(self):
        engine = VotingEngine()
        for dev in (RISK, LOW, CAP, "creator signature check pending"):
            for quote in (BRIDGE, IMPACT):
                with self.subTest(dev=dev, quote=quote):
                    history = {}
                    for when in (T,T+30):
                        c = token(dev_at=None, dev_status=dev, dev_prior_launches=None, whale_wallets=1,
                                  closes=(1.02,1.01,1.), quote_full=False, quote_status=quote,
                                  observed_at=when, flow_at=when, sale_at=when)
                        d, p = await engine.evaluate(c, BOOK, when)
                        self.assertEqual((d.yes, d.approved, d.vetoes, d.faults),
                                         (4,False,("MACRO_CHIEF",),()))
                        record = dict(event="skip", source="live", mint=c.mint, at=when,
                                      roster="flip12-v1", entered=False, reference_only=False,
                                      votes=d.votes, approved=d.approved, vetoes=d.vetoes, yes=d.yes,
                                      faults=d.faults, evidence=asdict(c), sniper_trigger=trigger(c),
                                      **describe(c,p,when))
                        remember(history, record, when)
                    hint = history[(c.mint,c.pair)]
                    self.assertEqual(hint.penalty(c,T+60),1)
                    self.assertEqual(hint.penalty(replace(c, closes=(.94,.96,.98)), T+60),0)
                    self.assertEqual((await engine.evaluate(c,BOOK,when))[0],d)
