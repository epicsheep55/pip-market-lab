"""The optional Grok review uses an isolated budget and in-memory HTTP only."""
from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx

from core.models import AGENTS
from core.portfolio import Portfolio
from core.voting_engine import VotingEngine, tally
from data import grok
from data.mock import strong

NOW = 1_800_000_000


def response(*, finish="stop", **changes):
    result = {"risk": 4, "evidence": ["liquidity_usd", "top10_pct"], "missing_data": [], **changes}
    message = {"content": json.dumps(result)}
    return httpx.Response(200, json={"choices": [{"finish_reason": finish, "message": message}]})


def guard(decision):
    return next(v for v in decision.votes if v["agent"] == "RUG_GUARD")


class GrokTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.budget = self.root / "review_budget.json"
        self.now = NOW
        self.env = {"ENABLE_GROK_REVIEW": "true", "XAI_API_KEY": "fake-key", "XAI_MODEL": "test-model"}
        self.enterContext(patch.object(grok, "os", SimpleNamespace(getenv=self.env.get)))
        self.enterContext(patch.object(grok, "time", SimpleNamespace(time=lambda: self.now)))
        self.calls = []
        self.reply = response

        async def handler(request):
            self.calls.append(request)
            await asyncio.sleep(0)
            return self.reply()

        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.MockTransport(handler), follow_redirects=True, trust_env=False))
        self.token = strong(NOW, source="live", mint="fixture-mint", symbol="UNTRUSTED",
                            creator="fixture-creator", notes=("PRIVATE-NOTE",))
        self.account = Portfolio(None)
        self.account.mark({self.token.mint: self.token.price}, NOW, NOW)
        self.decision, self.plan = await VotingEngine().evaluate(self.token, self.account.snapshot(), NOW)
        self.assertEqual(self.decision.yes, 12)
        self.assertTrue(self.decision.approved)

    async def review(self, **options):
        return await grok.review(self.client, options.get("token", self.token),
                                 options.get("decision", self.decision), options.get("root", self.root))

    def assert_veto(self, result):
        self.assertFalse(result.approved)
        self.assertEqual(result.vetoes, ("RUG_GUARD",))
        self.assertEqual(result.yes, 11)
        self.assertEqual(guard(result)["confidence"], 0)
        self.assertFalse(self.account.enter(self.token, self.plan, result, NOW)[0])

    async def test_no_request_without_explicit_opt_in(self):
        for flag in ("", "1", "yes", "false"):
            self.env["ENABLE_GROK_REVIEW"] = flag
            self.assertIs(await self.review(), self.decision)
        del self.env["ENABLE_GROK_REVIEW"]
        self.assertIs(await self.review(), self.decision)
        self.assertFalse(self.calls)
        self.assertFalse(self.budget.exists())

    async def test_mocks_and_rejected_ballots_never_call_or_gain_approval(self):
        mock = replace(self.token, source="mock")
        demo = replace(self.decision, binding=(mock, self.plan))
        self.assertIs(await self.review(token=mock, decision=demo), demo)
        for names in ({"RUG_GUARD"}, {"MACRO_CHIEF"}, {"TG_SCANNER", "WHALE_TRACKER", "MIGRATION"}):
            votes = [dict(v, vote="NO") if v["agent"] in names else v for v in self.decision.votes]
            denied = replace(tally(votes), binding=self.decision.binding)
            self.assertFalse(denied.approved)
            self.assertIs(await self.review(decision=denied), denied)
        self.assertFalse(self.calls)
        self.assertFalse(self.budget.exists())

    async def test_missing_key_or_model_fails_closed_before_spending(self):
        for key in ("XAI_API_KEY", "XAI_MODEL"):
            with patch.dict(self.env, {key: " "}):
                self.assert_veto(await self.review())
        self.assertFalse(self.calls)
        self.assertFalse(self.budget.exists())

    async def test_reject_unbound_or_wrong_candidate_before_spending(self):
        for binding in (None, (), (self.token,), [self.token, self.plan]):
            with self.subTest(binding=type(binding).__name__):
                self.assert_veto(await self.review(decision=replace(self.decision, binding=binding)))
        self.assert_veto(await self.review(token=replace(self.token, liquidity_usd=99000)))
        self.assertFalse(self.calls)
        self.assertFalse(self.budget.exists())

    async def test_request_limits_context_to_metrics_and_uses_strict_schema(self):
        self.assertTrue((await self.review()).approved)
        request, = self.calls
        self.assertEqual(request.method, "POST")
        self.assertEqual(request.url.scheme, "https")
        self.assertEqual(request.headers["authorization"], "Bearer fake-key")
        body = json.loads(request.content)
        self.assertEqual(body["model"], "test-model")
        self.assertTrue(body["response_format"]["json_schema"]["strict"])
        self.assertEqual(json.loads(body["messages"][-1]["content"]),
                         {k: getattr(self.token, k) for k in grok.FIELDS})
        for text in ("fake-key", self.token.creator, self.token.symbol, self.token.mint,
                     self.token.notes[0], self.token.pair):
            self.assertNotIn(text, request.content.decode())
            self.assertNotIn(text, self.budget.read_text(encoding="utf-8"))

    async def test_four_is_accepted_using_local_values_and_preserving_binding(self):
        result = await self.review()
        self.assertEqual(tuple(v["agent"] for v in result.votes), AGENTS)
        self.assertTrue(result.approved)
        self.assertEqual(result.binding, (self.token, self.plan))
        self.assertEqual(result.yes, 12)
        self.assertEqual(guard(result)["confidence"], guard(self.decision)["confidence"])
        self.assertIn("Grok 4/10", guard(result)["reason"])
        self.assertIn("liquidity_usd=120000", guard(result)["reason"])
        self.assertIn("top10_pct=28.0", guard(result)["reason"])
        for old, new in zip(self.decision.votes, result.votes):
            if old["agent"] != "RUG_GUARD":
                self.assertEqual(old, new)
        self.assertFalse(self.account.enter(replace(self.token, pair="elsewhere"), self.plan, result, NOW)[0])
        self.assertFalse(self.account.enter(self.token, replace(self.plan, amount=25), result, NOW)[0])
        self.assertTrue(self.account.enter(self.token, self.plan, result, NOW)[0])

    async def test_five_or_even_one_reported_gap_blocks_without_copying_model_text(self):
        self.reply = lambda: response(risk=5)
        rejected = await self.review()
        self.assert_veto(rejected)
        self.assertIn("Grok 5/10", guard(rejected)["reason"])
        self.assertEqual(rejected.binding, self.decision.binding)
        self.reply = lambda: response(risk=0, missing_data=["untrusted model message"])
        gap = await self.review()
        self.assert_veto(gap)
        self.assertIn("data gaps", guard(gap)["reason"])
        self.assertNotIn("untrusted model message", repr(gap.votes))

    async def test_review_keeps_existing_dissent_at_exact_threshold(self):
        votes = [dict(v, vote="NO") if v["agent"] in {"X_SENTIMENT", "DEV_WATCHER"}
                 else v for v in self.decision.votes]
        ten = replace(tally(votes), binding=self.decision.binding)
        self.assertEqual(ten.yes, 10)
        accepted = await self.review(decision=ten)
        self.assertTrue(accepted.approved)
        self.assertEqual(accepted.yes, 10)
        self.reply = lambda: response(risk=10)
        denied = await self.review(decision=ten)
        self.assertFalse(denied.approved)
        self.assertEqual(denied.yes, 9)
        self.assertEqual(denied.vetoes, ("RUG_GUARD",))
        self.assertEqual(ten.yes, 10)
        self.assertEqual(guard(ten)["vote"], "YES")

    async def test_malformed_or_unverified_evidence_never_passes(self):
        cases = [
            {"risk": -1}, {"risk": 11}, {"risk": True}, {"risk": 3.0}, {"risk": "0"},
            {"evidence": ["age_minutes"]}, {"evidence": ["age_minutes"] * 2},
            {"evidence": ["mint_disabled", "made_up"]}, {"evidence": "age_minutes"},
            {"evidence": [[], "age_minutes"]}, {"missing_data": None},
            {"finish": "length"}, {"unrecognized": "model prose"},
        ]
        for i, changes in enumerate(cases):
            with self.subTest(changes=changes):
                self.reply = lambda row=changes: response(**row)
                # Each payload gets its own budget so a quota rejection cannot mask a failure.
                self.assert_veto(await self.review(root=self.root / str(i)))
                self.assertEqual(len(self.calls), i + 1)

    async def test_cannot_cite_a_field_with_no_observed_value(self):
        token = replace(self.token, dev_rugs=None)
        decision = replace(self.decision, binding=(token, self.plan))
        self.reply = lambda: response(evidence=["dev_rugs", "top10_pct"])
        self.assert_veto(await self.review(token=token, decision=decision))
        self.assertEqual(len(self.calls), 1)

    async def test_redirect_errors_and_incomplete_responses_fail_closed(self):
        cases = [httpx.Response(302, headers={"Location": "https://invalid.example/"}),
                 httpx.Response(429), httpx.Response(503), httpx.Response(200, text="not JSON"),
                 httpx.Response(200, json={"choices": []}), httpx.Response(200, json={})]
        for i, reply in enumerate(cases):
            with self.subTest(i=i):
                self.reply = lambda answer=reply: answer
                self.assert_veto(await self.review(root=self.root / str(i)))
                self.assertEqual(len(self.calls), i + 1)

    async def test_timeout_attempts_count_and_expire_on_a_rolling_hour(self):
        def timeout():
            raise httpx.ReadTimeout("do not log request secrets")

        self.reply = timeout
        for delay in (0, 1, 5, 60):
            self.now = NOW + delay
            result = await self.review()
            self.assert_veto(result)
            self.assertNotIn("request secrets", repr(result.votes))
        self.assertEqual(len(self.calls), 4)
        self.reply = response
        self.now = NOW + 3599
        blocked = await self.review()
        self.assert_veto(blocked)
        self.assertIn("cap", guard(blocked)["reason"])
        self.assertEqual(len(self.calls), 4)
        self.now = NOW + 3600
        self.assertTrue((await self.review()).approved)
        self.assert_veto(await self.review())
        self.assertEqual(len(self.calls), 5)
        self.assertEqual(json.loads(self.budget.read_text(encoding="utf-8"))["attempts"],
                         [NOW + 1, NOW + 5, NOW + 60, NOW + 3600])

    async def test_shared_budget_across_concurrent_ballots_and_corrupt_state(self):
        results = await asyncio.gather(*(self.review() for _ in range(6)))
        self.assertEqual(sum(d.approved for d in results), 4)
        self.assertEqual(len(self.calls), 4)
        self.budget.write_text("{broken", encoding="utf-8")
        self.assert_veto(await self.review())
        self.assertEqual(len(self.calls), 4)

    async def test_cancellation_propagates_and_reserves_the_attempt(self):
        def cancel():
            raise asyncio.CancelledError

        self.reply = cancel
        with self.assertRaises(asyncio.CancelledError):
            await self.review()
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(json.loads(self.budget.read_text(encoding="utf-8"))["attempts"], [NOW])
