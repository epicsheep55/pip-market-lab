"""Use fixed fictional observations only. No network, accounts or session required."""
import dataclasses
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from core.evidence_status import describe
from core.models import Batch
from core.pipeline import Pipeline, x_slot
from core.voting_engine import VotingEngine
from dashboard.server import _scan, recent
from data.mock import strong
from tests.test_balance_votes import _funded

NOW = 1800000000
BOOK = _funded("8.27", armed=True, authorized=True, pending=False, cash=7.68)
PRIVATE = {"ENABLE_WEIR": "true", "ENABLE_TELEGRAM_PUBLIC": "true"}


def token(**updates):
    # An observed volatile day produces the actual smaller size without changing limits.
    params = dict(source="live", ticket=.42, volatility_pct=13,
                  x_at=None, x_mentions=None, x_independent=None, tg_mentions=None,
                  tg_independent=None, tg_at=None, tg_forwarded=None, tg_x_copies=None)
    return strong(NOW, **(params | updates))


async def report(c, book=BOOK):
    d, p = await VotingEngine().evaluate(c, book, NOW)
    return dict(votes=list(d.votes), yes=d.yes, approved=d.approved, faults=list(d.faults),
                vetoes=list(d.vetoes), roster="flip12-v1", reference_only=book.get("reference_only", False),
                event="approval" if d.approved else "skip", source="live", **describe(c,p,NOW))


class VoteMath(unittest.IsolatedAsyncioTestCase):
    async def test_exact_minimum_with_realistic_small_order_and_two_missing_social_sources(self):
        ten = await report(token())
        self.assertTrue(ten["approved"])
        self.assertEqual(ten["yes"],10)
        path = _scan(ten)["vote_path"]
        self.assertEqual(path, dict(other_yes=10, social_yes=0, missing_social=["X_SENTIMENT","TG_SCANNER"],
                                    max_with_social=12, needed=0, vetoed=False, watches_only=False))
        nine = await report(token(dev_at=None, dev_prior_launches=None))
        self.assertEqual((nine["approved"],nine["yes"]),(False,9))
        lifted = await report(token(dev_at=None, dev_prior_launches=None, x_at=NOW,
                                    x_mentions=16, x_independent=12))
        self.assertEqual((lifted["approved"],lifted["yes"]),(True,10))
        self.assertEqual(_scan(lifted)["vote_path"]["missing_social"],["TG_SCANNER"])

    async def test_six_cannot_reach_ten_through_social_alone(self):
        c = token(whale_wallets=1, dev_at=None, volume_windows=2, closes=(.99,.98,.97))
        row = await report(c)
        self.assertEqual((row["yes"],row["vetoes"]),(6,[]))
        path = _scan(row)["vote_path"]
        self.assertEqual((path["needed"],path["max_with_social"]),(4,8))
        with tempfile.TemporaryDirectory() as folder:
            pathfile = Path(folder) / "decisions.jsonl"
            pathfile.write_text(json.dumps(row) + "\n",encoding="utf8")
            self.assertEqual(recent(Path(folder))[0]["vote_path"],path)

    async def test_measured_social_no_veto_and_watch_state_are_distinct(self):
        row = await report(token(x_at=NOW,x_mentions=13,x_independent=4))
        path = _scan(row)["vote_path"]
        self.assertEqual((path["max_with_social"],path["missing_social"]),(11,["TG_SCANNER"]))
        veto = await report(token(dev_rugs=1,x_at=NOW,x_mentions=19,x_independent=14,
                                  tg_at=NOW,tg_mentions=22,tg_independent=15,
                                  tg_forwarded=1,tg_x_copies=0))
        self.assertEqual((veto["yes"],veto["approved"]),(10,False))
        self.assertTrue(_scan(veto)["vote_path"]["vetoed"])
        off = await report(token(),BOOK | dict(armed=False,reference_only=True))
        self.assertTrue(_scan(off)["vote_path"]["watches_only"])
        self.assertLessEqual(_scan(off)["vote_path"]["max_with_social"],9)

    async def test_recount_discards_unsupported_or_inconsistent_data(self):
        row = await report(token())
        for changed in (dict(votes=row["votes"][:-1]), dict(yes=12),dict(vetoes=["MACRO_CHIEF"]),
                        dict(faults=["error"]),dict(approved=False),dict(roster="old"),
                        dict(votes=[row["votes"][0]]*12),dict(reference_only=True)):
            self.assertNotIn("vote_path",_scan(row | changed))
        self.assertNotIn("injected",_scan(row | {"vote_path":{"injected":"unsafe"}})["vote_path"])


class BudgetedRead(unittest.IsolatedAsyncioTestCase):
    async def test_sample_only_when_it_can_change_the_funded_result(self):
        # Without authorized Telegram posts, exactly nine other approvals are needed.
        good = token()
        gap = token(dev_prior_launches=None, dev_at=None)
        eight = dataclasses.replace(gap, volume_windows=2)
        with patch.dict(os.environ, PRIVATE, clear=True):
            self.assertIsNone(await x_slot([good, eight], BOOK, NOW))
            self.assertEqual(await x_slot([good, eight, gap], BOOK, NOW),2)
            for row in (dict(dev_rugs=1), dict(sale_at=NOW-121), dict(impact_pct=1.01),
                        dict(volatility_pct=22), dict(quote_at=NOW-61), dict(closes=(1.,)),
                        dict(whale_dominance_pct=55),dict(migration_verified=False)):
                self.assertIsNone(await x_slot([dataclasses.replace(gap,**row)],BOOK,NOW))
            for change in (dict(armed=False),dict(reference_only=True),dict(stale=["x"]),
                           dict(capital_exact="bad"),dict(positions=[{}, {}, {}])):
                self.assertIsNone(await x_slot([gap],BOOK | change,NOW))

    async def test_telegram_must_be_an_active_opted_in_post_source_for_eight(self):
        eight = token(dev_at=None, volume_windows=2)
        nine = token(dev_at=None)
        for bot, export, consent, expect in ((True,False,True,0),(False,True,True,0),
                                             (True,True,True,None),(True,False,False,None),
                                             (False,False,True,None)):
            settings = dict(ENABLE_TELEGRAM_BOT=str(bot),ENABLE_TELEGRAM_EXPORT=str(export),
                            TELEGRAM_CONSENT_CONFIRMED=str(consent))
            with patch.dict(os.environ,PRIVATE | settings,clear=True):
                self.assertEqual(await x_slot([eight],BOOK,NOW),expect)
                self.assertEqual(await x_slot([eight,nine],BOOK,NOW),1)

    async def test_estimate_never_enters_the_worker_result_or_erases_a_missing_vote(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,PRIVATE,clear=True):
            account = SimpleNamespace(snapshot=lambda:dict(BOOK,mode="live",history=[]),
                                      voting_snapshot=lambda:dict(BOOK))
            engine = VotingEngine()
            pipe = Pipeline(Path(tmp),account,engine=engine)
            evidence = token(dev_at=None, dev_prior_launches=None)
            with (patch.object(pipe, "_complete", AsyncMock(return_value=evidence)),
                  patch.object(pipe, "_routes", AsyncMock(return_value=evidence)),
                  patch.object(pipe, "_social", AsyncMock(return_value=evidence)) as social,
                  patch.object(engine,"evaluate",wraps=engine.evaluate) as actual):
                await pipe.process(Batch(source="live",candidates=[evidence]),client=object(),now=NOW)
            self.assertTrue(social.await_args.kwargs["selected"])
            self.assertEqual(actual.await_count,1)
            row=pipe.status["scans"][0]
            self.assertEqual((row["yes"],len(row["votes"]),row["approved"],row["entered"]),(9,12,False,False))
