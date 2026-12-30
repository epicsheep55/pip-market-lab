"""A ballot remains separate from a market observation, an order and a fill."""
from dataclasses import replace
import unittest
from unittest.mock import patch

from core.followups import FollowUps, public_followups
from core.models import AGENTS, Candidate
from core.review_summary import ReviewSummary, public_summary
from core.voting_engine import tally

T = 1_800_000_000


def fixture(*, at=T, mint="A", no=("TG_SCANNER", "DEV_WATCHER", "X_SENTIMENT"), cycle=1):
    votes = [dict(agent=k, vote="NO" if k in no else "YES", confidence=72, reason="observed") for k in AGENTS]
    d = tally(votes)
    row = dict(source="live", at=at, cycle=cycle, price=2., roster="flip12-v1", reference_only=False,
               mint=mint, amount=.62, quote_coverage=True, votes=d.votes, approved=d.approved,
               vetoes=d.vetoes, yes=d.yes, faults=d.faults)
    c = Candidate(mint, "Ticker", 2., at-10, pair="Pool", quote_mint="USDC", dex_id="pumpswap",
                  quote_pool="Pool", quote_mint_in_scope=mint, quote_at=at-8, exit_quote_at=at-3,
                  entry_quote_raw=620000, tokens_quote_raw=830, return_quote_raw=601400,
                  quote_status="verified", quote_full=True, impact_pct=.9)
    return row, c


class Counters(unittest.TestCase):
    def test_verified_ballots_only_and_unique_cohorts(self):
        a, _ = fixture()
        b, _ = fixture(mint="B", no=("MACRO_CHIEF",))
        c, _ = fixture(mint="B", no=(), cycle=2)
        d, _ = fixture(mint="C", no=("WHALE_TRACKER", "TG_SCANNER"), cycle=2)
        stats = ReviewSummary()
        self.assertIsNone(stats.observe([{}, None, a | {"source":"mock"}]))
        out = stats.observe([a, a, b, c, d])
        self.assertEqual((out["reviews"], out["scans"], out["distinct_mints"]), (4,2,3))
        self.assertEqual((out["approved"],out["both_vetoes_passed"],out["both_flow"]), (2,3,3))
        self.assertEqual(out["both_flow_clear"], 2)
        self.assertEqual((out["top_yes"],out["wallet_sized"],out["roundtrips"]), (12,4,4))
        for mismatch in (True, -1, 1, 4):
            self.assertIsNone(public_summary(out | {"both_flow_clear": mismatch}))
        legacy = {k: v for k, v in out.items() if k != "both_flow_clear"}
        self.assertEqual(public_summary(legacy), legacy)
        self.assertEqual(out, stats.observe([dict(a, mint="D")]))
        self.assertEqual(out, public_summary(out | {"wallet":"private"}))
        for issue in ({"smart_money":False},{"end":T-1},{"approvals":8,"approved":6},{"top_yes":3},
                      {"complete":0},{"volume_flow":2},{"distinct_mints":0},{"scans":1}):
            self.assertIsNone(public_summary(out | issue))

    def test_flow_and_risk_must_agree_on_the_same_ballot(self):
        one, _ = fixture(no=("RUG_GUARD",))
        two, _ = fixture(no=("MACRO_CHIEF",), mint="B")
        three, _ = fixture(no=("VOLUME_ANALYST",), mint="C")
        out = ReviewSummary().observe([one, two, three])
        self.assertEqual((out["both_flow"], out["both_vetoes_passed"], out["both_flow_clear"]), (2, 1, 0))
        self.assertEqual(out["approved"], 1)

    def test_partial_legacy_or_inconsistent_cannot_enter_positive_counts(self):
        good, _ = fixture(no=())
        bad = [good|dict(mint=f"bad{i}", **issue) for i,issue in enumerate((
            dict(approved=False), dict(yes=10), dict(vetoes=["MACRO_CHIEF"]),
            dict(faults=["a"]), dict(reference_only=True), dict(votes=good["votes"][:-1])))]
        out = ReviewSummary().observe(bad+[good|dict(roster="legacy")])
        self.assertEqual(out["reviews"],len(bad))
        for k in ("approved","complete","roundtrips","both_vetoes_passed","top_yes","smart_money","volume_flow"):
            self.assertEqual(out[k],0)

    def test_bounded_and_no_stored_identifiers_in_output(self):
        stats = ReviewSummary()
        initial,_ = fixture(no=())
        stats.observe([initial])
        for i in range(2,182):
            row,_ = fixture(mint="SensitiveCoin", cycle=i, at=T+i)
            out=stats.observe([row])
        self.assertEqual(out["reviews"],180)
        self.assertEqual(out["top_yes"],9)
        self.assertNotIn("Sensitive",str(out))


class LaterMarks(unittest.TestCase):
    def setUp(self):
        self.study = FollowUps()
        self.row,self.token = fixture()

    def tick(self, elapsed, price, **changes):
        t = T+elapsed
        if price is None:
            return self.study.measure((), t)
        return self.study.measure([replace(self.token, **(dict(price=price,observed_at=t)|changes))],t)

    def test_first_price_exact_pool_both_clocks_only_no_lookahead(self):
        self.study.start(self.row,self.token)
        self.assertEqual(self.tick(299,99)["tokens"],1)
        self.assertEqual(self.tick(300,2.5)["five"]["due"],0)
        self.tick(314,4)
        out=self.tick(360,5)
        self.assertEqual(out["median_gap_pct"],3)
        self.assertEqual(out["approvals"],0)
        self.assertEqual(out["five"],dict(due=1,matched=1,higher=1,median_move_pct=25))
        self.tick(959,1.8)
        out=self.tick(960,None)
        self.assertAlmostEqual(out["fifteen"]["median_move_pct"],-10)
        self.assertEqual(out["fifteen"]["higher"],0)
        self.assertNotIn("Pool",str(out))
        self.assertTrue(self.study.measure([],T+959) is None)
        self.assertIsNone(FollowUps().measure([],T+960))

    def test_stale_cross_pool_conflict_late_different_quote_or_future_cannot_fill(self):
        self.study.start(self.row,self.token)
        for i,change in enumerate([dict(observed_at=T+299),dict(observed_at=T+400),
                                   dict(pair="other"),dict(quote_mint="SOL"),dict(mint="B"),
                                   dict(dex_id="raydium"),dict(source="mock"),dict(price=float("nan"))]):
            quote = replace(self.token,**(dict(observed_at=T+300+i)|change))
            self.study.measure([quote],T+300+i)
        q = replace(self.token, observed_at=T+310)
        self.study.measure([q, replace(q, price=4)],T+310)
        self.tick(340,10)
        out = self.tick(360,2.7,observed_at=T+359)
        self.assertEqual(out["five"],dict(due=1,matched=0,higher=0,median_move_pct=None))
        out=self.tick(960,90)
        self.assertEqual(out["fifteen"]["matched"],0)

    def test_never_start_on_bad_risk_or_wrong_size_or_only_a_wallet_preview(self):
        for no in (("RUG_GUARD",),("MACRO_CHIEF",),("POSITION_SIZER",)):
            self.study.start(*fixture(no=no))
        for fields in (dict(source="mock"),dict(amount=.72),dict(reference_only=True),dict(faults=["timeout"]),
                       dict(approved=True),dict(quote_coverage=False),dict(roster="earlier"),dict(mint="B")):
            self.study.start(self.row|fields,self.token)
        for change in (dict(quote_pool="B"),dict(observed_at=T+5),dict(exit_quote_at=T-42),
                       dict(entry_quote_raw=0),dict(quote_full=False),dict(quote_status="pending")):
            self.study.start(self.row,replace(self.token,**change))
        self.assertIsNone(self.tick(10,None))

    def test_duplicate_does_not_replace_miss_with_later_approval(self):
        self.study.start(self.row,self.token)
        self.study.start(*fixture(no=(),at=T+10))
        self.study.start(*fixture(mint="B",no=()))
        self.tick(300,2.2)
        out=self.tick(361,None)
        self.assertEqual((out["tokens"],out["approvals"]),(2,1))
        self.assertEqual((out["five"]["matched"],out["five"]["due"]),(1,2))
        self.assertEqual(out,public_followups(out | dict(secret="ignore")))
        for bad in [dict(matched=3),dict(higher=2),dict(median_move_pct=True),dict(due=0),
                    dict(median_move_pct=None),dict(median_move_pct=float("inf"))]:
            self.assertIsNone(public_followups(out|dict(five=out["five"]|bad)))

    def test_future_start_and_contradictory_first_snapshot(self):
        self.study.start(self.row,self.token)
        self.assertIsNone(self.tick(-1,None))
        self.tick(300,3)
        self.tick(320,2.7,observed_at=T+300)
        self.tick(330,3)
        out=self.tick(360,None)
        self.assertEqual(out["five"]["matched"],0)
        self.assertIsNone(public_followups(out|dict(five=dict(
            due=1,matched=1,higher=0,median_move_pct=4))))

    def test_collapse_near_zero_remains_an_observation(self):
        self.study.start(self.row | dict(price=.69), replace(self.token,price=.69))
        self.tick(300,1e-20)
        out=self.tick(360,None)
        self.assertEqual(out["five"]["matched"],1)
        self.assertEqual(out["five"]["median_move_pct"],-100)

    def test_consumption_is_bounded(self):
        with patch("core.followups._LIMIT",1):
            self.study.start(*fixture())
            self.study.start(*fixture(no=(),mint="B"))
            out=self.tick(360,None)
            self.assertEqual((out["tokens"],out["approvals"]),(1,0))
