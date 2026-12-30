"""Synthetic observations only. A notice must never change an admission outcome."""
import asyncio
import copy
import unittest

from live.preflight import PreflightError, _balance_reason
from live.session import _pause_notice
from tests.test_preflight import FakeRPC, SOL, FEE


def arrays(rpc, n, start, end):
    # Divide the rest between dummy accounts to conserve lamports after fee.
    balance = 100_000_000
    rpc.sim.update(preBalances=[start, balance] + [0] * (n - 2),
                   postBalances=[end, balance + start - end - FEE] + [0] * (n - 2))
    rpc.after[0]['lamports'] = end


class Explain(unittest.IsolatedAsyncioTestCase):
    async def pair(self, sell=False, middle=False):
        ref = FakeRPC(sell, middle)
        prepared = await ref.prepare()
        msg = prepared.message
        n = len(msg.account_keys) + sum(len(x.writable_indexes) + len(x.readonly_indexes)
                                        for x in msg.address_table_lookups)
        self.assertGreater(n, len(msg.account_keys))
        return FakeRPC(sell, middle), n, msg

    async def refused(self, rpc, key):
        with self.assertRaises(PreflightError) as caught:
            await rpc.prepare()
        self.assertEqual(caught.exception.args, ("Unexpected SOL movement (" + key + ")",))
        self.assertEqual([m for m, _ in rpc.calls].count("simulateTransaction"), 1)
        self.assertNotIn("getBlockHeight", dict(rpc.calls))
        self.assertEqual(rpc.calls[-1][0], "simulateTransaction")
        for stage in ("entry", "exit"):
            notice = _pause_notice(caught.exception, stage, pending=False)
            self.assertIn('trial', notice.lower())
            self.assertNotRegex(notice, r'[0-9]|SAMPLE|detail|(?:https?)://')
            self.assertNotIn('trial', _pause_notice(caught.exception, stage, pending=True).lower())
            self.assertNotIn('trial', _pause_notice(caught.exception, 'submit', pending=False).lower())

    async def test_no_arrays(self):
        for shift, code in ((-1, 'low end'), (1, 'high end')):
            rpc = FakeRPC()
            rpc.after[0]["lamports"] += shift
            await self.refused(rpc, code)

    async def test_distinct_effects(self):
        for sell, middle in ((False, False), (True, False), (False, True)):
            for start, delta, key in ((0, -1, 'more'), (0, 1, 'less'), (100, 0, 'start'),
                                      (-100, 0, 'start'), (-43, -1, 'both'), (100, -1, 'both')):
                with self.subTest(sell=sell, middle=middle, start=start, delta=delta):
                    rpc, n, msg = await self.pair(sell, middle)
                    arrays(rpc, n, SOL + start, SOL + start - FEE - rpc.rent + delta)
                    await self.refused(rpc, key)

    async def test_malformed_arrays_never_supply_detail(self):
        raw, n, msg = await self.pair()
        end = SOL - raw.rent - FEE - 7
        arrays(raw, n, SOL, end)
        for field in ('preBalances', 'postBalances'):
            for bad in (None, 'SAMPLE', False, {}, -5, [0] * (n - 1), [1] * (n + 1),
                        [0] * 1000, [[1]] * n):
                with self.subTest(field=field):
                    payload = copy.deepcopy(raw.sim)
                    payload[field] = bad
                    self.assertEqual(_balance_reason(msg, payload, SOL, raw.rent, FEE, end),
                                     "Unexpected SOL movement (low end)")
            for bad in (True, False, 1.0, 2**64, -1, "https://SAMPLE", {}, 5):
                rpc = FakeRPC()
                arrays(rpc, n, SOL, end)
                rpc.sim[field][-1] = bad
                await self.refused(rpc, "low end")

    async def test_end_disagreement_even_with_consistent_total(self):
        rpc, n, msg = await self.pair()
        end = SOL - FEE - rpc.rent + 15
        arrays(rpc, n, SOL, end)
        rpc.sim['postBalances'][0] -= 1
        rpc.sim['postBalances'][1] += 1
        await self.refused(rpc, "high end")

    async def test_missing_fee(self):
        rpc, n, msg = await self.pair()
        arrays(rpc, n, SOL, SOL - FEE - rpc.rent - 1)
        del rpc.sim["fee"]
        await self.refused(rpc, "low end")

    async def test_mismatched_fee_stays_first(self):
        rpc = FakeRPC()
        rpc.sim['fee'] += 1
        rpc.after[0]['lamports'] += 1
        with self.assertRaisesRegex(PreflightError, 'Inconsistent network fee'):
            await rpc.prepare()

    async def test_failed_trial_is_not_a_price_difference(self):
        rpc = FakeRPC()
        rpc.sim['err'] = "SAMPLE"
        rpc.after[0]['lamports'] += 1
        with self.assertRaisesRegex(PreflightError, '^Transaction simulation failed$'):
            await rpc.prepare()

    async def test_offsetting_change_outside_diagnostic(self):
        # Known limitation. Old net comparison sees the expected ending amount.
        # Diagnostic confined to the error branch cannot catch offsetting changes.
        rpc, n, msg = await self.pair()
        arrays(rpc, n, SOL + 17, SOL - FEE - rpc.rent)
        result = await rpc.prepare()
        self.assertEqual(result.message, msg)
        self.assertEqual(result.fee, FEE)

    async def test_ordinary_success_unchanged(self):
        rpc, n, msg = await self.pair()
        arrays(rpc, n, SOL, SOL - FEE - rpc.rent)
        result = await rpc.prepare()
        self.assertEqual(result.message, msg)
        self.assertEqual([k for k, _ in rpc.calls].count('simulateTransaction'), 1)

    async def test_cancel_propagates(self):
        rpc = FakeRPC()
        normal = rpc.call
        async def cancel(name, args):
            if name == 'simulateTransaction':
                raise asyncio.CancelledError
            return await normal(name, args)
        rpc.call = cancel
        with self.assertRaises(asyncio.CancelledError):
            await rpc.prepare()
