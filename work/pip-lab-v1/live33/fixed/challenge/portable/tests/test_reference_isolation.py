"""Exercise the staged selector, caller and ballot with entirely inert inputs."""
from dataclasses import replace
from decimal import Decimal
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from core import pipeline as p
from data.mock import strong
from data.reference_rate import Stamp, capture
from live.tokens import TOKEN_2022, WSOL
from tests.test_migration import MINT, POOL

NOW, TICK = 1_700_000_000, 1_000_000_000
CLOCK = SimpleNamespace(time=lambda: NOW, monotonic_ns=lambda: TICK)


class BallotsFinished(Exception):
    """Stop before any history, signal or ledger publication."""


class FakeDirectory:
    """Serve only a virtual DISARM flag and no files on disk."""

    def __truediv__(self, name):
        return SimpleNamespace(name=name, exists=lambda: False, with_name=self.__truediv__,
                               is_file=lambda: name == "DISARM")


class Scan(SimpleNamespace):
    _routes = p.Pipeline._routes
    _reference_window = p.Pipeline._reference_window
    process = p.Pipeline.process


class TestReferenceIsolation(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.object(p, "time", CLOCK))
        candidate = strong(NOW, source="live", mint=MINT, pair=POOL, quote_mint=WSOL,
                           token_program=TOKEN_2022, mint_check="verified · restricted routes",
                           dex_id="pumpswap", mint_decimals=6, liquidity_usd=80_000,
                           migration_source="Solana finalized · PumpSwap", price=.005,
                           closes=(.00465, .00475, .00485, .00495))
        self.token = p.clear_quote(candidate, "")
        self.book = dict(mode="live", execution="real", protective_stops_active=False,
                         reference_only=True, armed=False, authorized=False, connected=False,
                         funded=True, pending=False, positions=[], stale=[], halt_until=0,
                         cash=10., equity=10., usdc_price=1.)
        self.stamp = Stamp(NOW, TICK, 0, 0)
        self.proof = capture(self.token, cycle=1, slot=1000, block=1000, raw_usdc=Decimal(".9999"),
                             price_clock=self.stamp, mint_clock=self.stamp)
        self.assertIsNotNone(self.proof)

    async def test_initially_ineligible_preserves_existing_dispatch(self):
        expired = replace(self.proof, mint_clock=replace(self.stamp, age=30, tick_ns=TICK - 1))
        obs = self.proof.observation
        aliased = replace(self.proof, observation=obs[:6] + (6.0,) + obs[7:])
        active = dict(connected=True, armed=True, authorized=True, reference_only=False)
        for label, changes, proof, expected in (
            ("active", active, self.proof, dict(preview=True, usdc=1.)),
            ("ambiguous", dict(connected=0), self.proof, {}),
            ("pending", dict(pending=True), self.proof, {}),
            ("expired", {}, expired, {}),
            ("untrusted", {}, aliased, {}),
            ("other cycle", {}, replace(self.proof, cycle=2), {}),
            ("unavailable", {}, None, {}),
            ("stale book", dict(stale=["unavailable"]), self.proof, None),
        ):
            with self.subTest(case=label):
                reader = AsyncMock(return_value=self.token)
                selected, status = Mock(), Mock(return_value=True)
                with patch.object(p, "enrich_quotes", reader):
                    await Scan(mode="live", watching=True)._routes(
                        object(), self.token, self.book | changes,
                        reference=(1, proof, status, selected))
                selected.assert_not_called()
                if changes:
                    status.assert_not_called()
                if expected is None:
                    reader.assert_not_awaited()
                else:
                    reader.assert_awaited_once()
                    self.assertEqual(reader.await_args.kwargs, expected)

    async def test_disarm_change_during_dispatch_never_retries(self):
        state, samples, guards = [True], [], []

        async def interrupt(client, token, plan, *, preview, usdc, reference_guard):
            samples.append((preview, usdc, plan.amount, reference_guard(token, usdc)))
            state[0] = False
            samples.append(reference_guard(token, usdc))
            raise TimeoutError

        reader = AsyncMock(side_effect=interrupt)
        with patch.object(p, "enrich_quotes", reader):
            result = await Scan(mode="live", watching=True)._routes(
                object(), self.token, self.book,
                reference=(1, self.proof, lambda: state[0], guards.append))
        reader.assert_awaited_once()
        self.assertEqual(samples, [(True, .9999, .75, True), False])
        self.assertEqual(len(guards), 1)
        self.assertFalse(result.quote_full)
        self.assertEqual(result.quote_status, "Indicative route unavailable")

    async def test_positive_ballot_denied_before_optional_review(self):
        for selected in (False, True):
            with self.subTest(reference=selected):
                vote = p.Decision((), 12, (), True)
                evaluate = AsyncMock(return_value=(vote, p.make_plan(self.token, self.book)))
                review = AsyncMock(return_value=vote)
                reader = AsyncMock(return_value=self.token)
                changed = Mock(wraps=replace)

                def snapshot():
                    if evaluate.await_count:
                        raise BallotsFinished
                    return dict(self.book)

                status = dict(roster=p.ORIGINAL, cycle=0, reserved_cycle=1, phase="scanning",
                              run_id="inert", mode="live", paper=False, portfolio=self.book, scans=[])
                scan = Scan(mode="live", watching=True, cycle=0, run_id="inert", interval=60,
                            status=status, local_profiles=False, issuer_warnings=frozenset(),
                            dir=FakeDirectory(), mark=Mock(), account=SimpleNamespace(voting_snapshot=snapshot),
                            engine=SimpleNamespace(evaluate=evaluate), _complete=AsyncMock(return_value=self.token),
                            _social=AsyncMock(return_value=self.token), _public_size=AsyncMock(return_value=(None, "")))
                inputs = (self.proof,) if selected else ()
                with patch.multiple(p, enabled=lambda _: False, tg_guest=Mock(enabled=lambda: False),
                                    tg_growth=Mock(), os=Mock(getenv=lambda *_: ""),
                                    enrich_quotes=reader, review=review, replace=changed):
                    with self.assertRaises(BallotsFinished):
                        await scan.process(p.Batch([self.token], source="live"), now=NOW, client=object(),
                                           reference_inputs=inputs)
                evaluate.assert_awaited_once()
                reader.assert_awaited_once()
                self.assertEqual(reader.await_args.args[2].amount, .75)
                options = dict(reader.await_args.kwargs)
                edits = [c.kwargs for c in changed.call_args_list if c.args[0] is vote]
                if selected:
                    self.assertTrue(callable(options.pop("reference_guard")))
                    self.assertEqual(options, dict(preview=True, usdc=.9999))
                    self.assertEqual(edits, [dict(approved=False)])
                    review.assert_not_awaited()
                else:
                    self.assertEqual(options, {})
                    self.assertEqual(edits, [])
                    review.assert_awaited_once()
                    self.assertIs(review.await_args.args[2], vote)


if __name__ == "__main__":
    unittest.main()
