"""Creator refusal diagnostics against offline, in-memory providers."""
from dataclasses import replace
from types import SimpleNamespace
import time
import unittest

import httpx

from agents.market import dev_watcher
from agents.proof import dev_complete
from agents.risk import rug_issues
from data import creator
from tests import test_creator as fixtures
from tests.test_creator import NEW, OLD, OTHER, OWNER, report


LOW = {"level": "danger", "name": "Low Liquidity"}
LABEL = "prior liquidity flagged high risk"


class RefusalDetails(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixtures.CreatorTest.asyncSetUp
    handle = fixtures.CreatorTest.handle

    async def check(self, *reports, complete=True, token=None):
        self.reports = {doc["mint"]: doc for doc in reports}
        async with httpx.AsyncClient(transport=httpx.MockTransport(self.handle)) as client:
            return await creator.verify_history(
                client, token or self.c, list(self.reports), complete=complete)

    async def test_both_related_reports_can_explain_a_no_without_fabricating_a_rug(self):
        low = dict(LOW, score=1000, description="vendor description", value="vendor value")
        c = await self.check(*(dict(report(m), risks=[low]) for m in (OLD, OTHER)))
        self.assertEqual(c.dev_status, "2/2 prior RugCheck reports, " + LABEL)
        self.assertFalse(dev_complete(c, time.time()))
        self.assertIsNone(c.dev_at)
        self.assertIsNone(c.dev_rugs)
        self.assertIsNone(c.dev_dumps)
        self.assertIsNone(c.dev_prior_launches)
        self.assertEqual(rug_issues(c, time.time()), rug_issues(self.c, time.time()))
        vote = await dev_watcher(SimpleNamespace(token=c, now=time.time()))
        self.assertEqual((vote["vote"], vote["reason"]), ("NO", c.dev_status))
        self.assertNotIn("vendor", repr(c.notes))
        self.assertEqual(len(self.logs), 2)
        self.assertTrue(all(r.method == "GET" and r.url.host == "api.rugcheck.xyz"
                            for r in self.logs))

    async def test_one_precise_danger_and_one_clear_report(self):
        low = dict(report(OLD), risks=[LOW])
        for docs in ((low, report(OTHER)), (report(OTHER), low)):
            c = await self.check(*docs)
            self.assertEqual(c.dev_status, "2/2 prior RugCheck reports, " + LABEL)
            self.assertIsNone(c.dev_at)

    async def test_ambiguous_or_malformed_risk_is_not_relabelled(self):
        for risks in ([LOW, {"level":"danger","name":"Other"}],
                      [LOW, {"level":"info","name":"Other"}], [LOW, {}], [LOW, LOW],
                      [dict(LOW, name="low liquidity")], [dict(LOW, name="Low Liquidity ")],
                      [dict(LOW, description=None)], [dict(LOW, score=True)],
                      [dict(LOW, value=34)], [dict(LOW, extra="vendor text")],
                      [dict(LOW, level="unknown")], [dict(LOW, level=None)],
                      [{"name":"Low Liquidity"}], [{"level":"danger"}], [{}], None):
            with self.subTest(risks=risks):
                c = await self.check(dict(report(OLD), risks=risks))
                self.assertNotIn(LABEL, c.dev_status)
                self.assertIsNone(c.dev_at)
                self.assertIsNone(c.dev_rugs)
                self.assertIsNone(c.dev_dumps)
        self.assertTrue(all(r.url.host == "api.rugcheck.xyz" for r in self.logs))

    async def test_other_problem_or_incomplete_launch_list_does_not_claim_a_single_cause(self):
        low = dict(report(OLD), risks=[LOW])
        for changes in (dict(risks=[{"level":"danger","name":"Other"}]),
                        dict(events=None), dict(ownershipChanged=True),
                        dict(detectedAt="invalid"), dict(creator=NEW)):
            other = dict(report(OTHER), **changes)
            for docs in ((low, other), (other, low)):
                c = await self.check(*docs)
                self.assertNotIn(LABEL, c.dev_status)
                self.assertIsNone(c.dev_at)
        c = await self.check(low, complete=False)
        self.assertNotIn(LABEL, c.dev_status)
        self.assertIsNone(c.dev_at)
        c = await self.check(low, token=replace(self.c, mint_disabled=False))
        self.assertIn("authority still active", c.dev_status)

    async def test_rug_and_dump_warnings_always_take_precedence(self):
        for key, field in (("rugged", "dev_rugs"), ("dumped", "dev_dumps")):
            low = dict(report(OLD), risks=[LOW])
            flag = dict(report(OTHER), risks=[LOW], **{key:True})
            c = await self.check(low, flag)
            self.assertGreater(getattr(c, field), 0)
            self.assertIn("deployer risk observed", rug_issues(c, time.time()))
            self.assertNotIn(LABEL, c.dev_status)
            self.assertIsNone(c.dev_at)

    async def test_current_danger_is_never_described_as_a_prior_launch(self):
        self.reports[OLD]["risks"] = [LOW]
        current = dict(report(NEW), risks=[LOW], creatorTokens=[{"mint":OLD}])
        c = await creator.observe_launch(self.client, self.c, current)
        self.assertIn("unresolved project risk", c.dev_status)
        self.assertNotIn(LABEL, c.dev_status)
        self.assertIsNone(c.dev_at)

    async def test_allowlisted_detail_expires_with_its_report(self):
        self.reports[OLD]["risks"] = [LOW]
        for _ in range(2):
            c = await creator.verify_history(self.client, self.c, [OLD], complete=True)
            self.assertIn(LABEL, c.dev_status)
            self.assertIsNone(c.dev_at)
        self.assertEqual(len(self.logs), 1)
        # Simulate normal cache expiry. A new warning-level finding must still
        # pass every corroboration step to earn its normal approval.
        state = creator._states[self.client]
        key = ("rug", OWNER, OLD)
        state.summaries[key] = (time.monotonic()-1, state.summaries[key][1])
        self.reports[OLD]["risks"] = [dict(LOW, level="warn")]
        fresh = await creator.verify_history(self.client, self.c, [OLD], complete=True)
        self.assertTrue(dev_complete(fresh, time.time()))
        self.assertNotIn(LABEL, fresh.dev_status)
        self.assertEqual(sum(r.method == "POST" for r in self.logs), 3)
        self.assertEqual(sum(r.url.host == "api.rugcheck.xyz" for r in self.logs), 2)
