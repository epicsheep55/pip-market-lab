"""Check fixed messages and rejection boundaries with mock market data."""
from dataclasses import replace
from unittest import IsolatedAsyncioTestCase

from live.admission import Blocked
from tests import test_exchange as f


class EntryNotice(IsolatedAsyncioTestCase):
    setUp=f.ExchangeTests.setUp
    checked=f.ExchangeTests.checked
    orders=f.ExchangeTests.orders

    async def blocked(self,message,**kwargs):
        self.orders()
        self.feeds.reprice.return_value=replace(self.quotes,**kwargs)
        with self.assertRaises(Blocked)as caught:
            await self.checked()
        self.assertEqual(str(caught.exception),message)
        self.preflight.assert_not_awaited()
        self.assertEqual(len(self.requests),1)

    async def test_older_but_still_fresh(self):
        await self.blocked('Entry quote was older than the price used for the vote.',
                           quote_times={f.JUP:f.NOW-.01})

    async def test_other_pool(self):
        await self.blocked('Entry quote did not match the approved pool.',
                           pairs={f.JUP:f.address(11)})

    async def test_no_identifier(self):
        await self.blocked('Entry quote did not match the approved pool.',pairs={})

    async def test_do_not_echo_or_check_age_ahead_of_pool(self):
        await self.blocked('Entry quote did not match the approved pool.',
                           pairs={f.JUP:'untrusted labels'},quote_times={f.JUP:f.NOW-1})

    async def test_freshness_gate_precedes_both(self):
        await self.blocked('Missing independent price or depth',pairs={},quote_times={f.JUP:f.NOW-31})

    async def test_timestamp_equality_still_reaches_independent_checks(self):
        self.orders()
        self.assertEqual((await self.checked()).order,f.BUY)
        self.preflight.assert_awaited_once()
        self.assertEqual(len(self.requests),2)

    async def test_later_same_pool_still_checks_reverse_price(self):
        self.orders()
        intent=replace(f.BUY,observed_at=f.NOW-1)
        self.assertEqual((await self.checked(intent)).order,intent)
        self.preflight.assert_awaited_once()
        self.assertEqual(len(self.requests),2)
