"""Synthetic DexScreener transport only. Tests never prepare a real transaction."""
import asyncio
from dataclasses import replace
from email.utils import formatdate
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
import httpx
from data import feeds
from live.admission import Blocked
from tests import test_exchange as fake


def body(depth=40000, pool=fake.POOL, price=fake.PRICE):
    return [{"chainId": "solana", "pairAddress": pool, "baseToken": {"symbol":"TST", "address":fake.JUP},
             "liquidity": {"usd":depth}, "priceUsd":str(price)}]


def response(stamp=fake.NOW, age=None, data=None, status=200):
    h=[]
    if stamp is not None:
        h.append(("date",formatdate(stamp,usegmt=True) if type(stamp)in(int,float) else stamp))
    if age is not None:
        h.append(("age",str(age)))
    return httpx.Response(status,json=body() if data is None else data,headers=h)


class FreshEntry(IsolatedAsyncioTestCase):
    checked=fake.ExchangeTests.checked
    orders=fake.ExchangeTests.orders

    async def asyncSetUp(self):
        fake.ExchangeTests.setUp(self)
        self.calls=[]
        self.answers=[]
        def reply(request):
            self.calls.append(request)
            value=self.answers.pop(0)
            if isinstance(value,BaseException):raise value
            return value(request)if callable(value)else value
        self.feeds=await self.enterAsyncContext(feeds.MarketFeeds(transport=httpx.MockTransport(reply)))
        self.enterContext(patch.object(feeds,"time",SimpleNamespace(time=lambda:self.now,monotonic=lambda:900.)))
        self.orders()

    async def test_cache_knows_new_record(self):
        def server(req):
            return response(fake.NOW if req.headers.get("cache-control")=="no-cache" else fake.NOW-1)
        self.answers=[server,server,server]
        old=await self.feeds.reprice([fake.JUP])
        self.assertEqual(old.quote_times[fake.JUP],fake.NOW-1)
        result=await self.checked()
        self.assertEqual(result.reference_at,fake.NOW)
        self.assertEqual(result.order,fake.BUY)
        old_again=await self.feeds.reprice([fake.JUP])
        self.assertEqual(old_again.quote_times[fake.JUP],fake.NOW-1)
        self.assertEqual([c.headers.get("cache-control")for c in self.calls],[None,"no-cache",None])
        self.assertEqual({str(c.url)for c in self.calls},{feeds.DEX+'/tokens/v1/solana/'+fake.JUP})
        self.assertTrue(all(c.method=='GET' and not c.content for c in self.calls))
        self.assertEqual(len(self.requests),2)
        self.preflight.assert_awaited_once()

    async def cannot_enter(self, answer, expected=None):
        self.calls.clear()
        self.requests.clear()
        self.orders()
        self.answers=[answer]
        with self.assertRaises(Blocked) as exc:await self.checked()
        if expected:self.assertEqual(str(exc.exception),expected)
        self.preflight.assert_not_awaited()
        self.assertEqual(len(self.calls),1)
        self.assertEqual(len(self.requests),1)
        self.assertEqual(self.calls[0].headers.get("cache-control"),"no-cache")

    async def test_same_older_reply_stays_blocked(self):
        for result in (response(fake.NOW-1),response(fake.NOW,age=1),response(fake.NOW-11,age=2)):
            await self.cannot_enter(result,'Entry quote was older than the price used for the vote.')

    async def test_missing_or_invalid_clock_stays_blocked(self):
        for result in (response(None),response(None,age=0),response("garbled"),
                       response(formatdate(fake.NOW,usegmt=True)+" extra"),
                       response(formatdate(fake.NOW,usegmt=True)+", "+formatdate(fake.NOW-1,usegmt=True)),
                       response(fake.NOW+1),response(age="-1"),response(age="1.0"),
                       response(age="invalid"),response(age="1,0"),response(age="0.0"),
                       response(age=31),response(fake.NOW-31),
                       response("Sun, 15 Jan 2027 08:00:00")):
            with self.subTest(value=str(result.headers)):
                await self.cannot_enter(result,"Missing independent price or depth")

    async def test_duplicate_date_blocked(self):
        date=formatdate(fake.NOW,usegmt=True)
        await self.cannot_enter(httpx.Response(200,json=body(),headers=[('date',date),('date',date)]))

    async def test_stale_unchanged_when_date_absent_for_old_path(self):
        # A held-position request retains its existing interface and behavior.
        self.answers=[response(None)]
        result=await self.feeds.reprice([fake.JUP])
        self.assertEqual(result.quote_times[fake.JUP],fake.NOW)
        self.assertNotIn("cache-control",self.calls[0].headers)

    async def test_crossed_mark_and_depth_are_rejected(self):
        for case in (body(depth=24999),body(price=fake.PRICE*0.8),body(price=fake.PRICE*1.2),
                     body(pool=fake.address(11)),[],{"missing":True}):
            await self.cannot_enter(response(data=case))

    async def test_error_does_not_repeat(self):
        for item in (response(status=304),response(status=500),response(status=403),httpx.ReadTimeout('test')):
            await self.cannot_enter(item)

    async def test_cooldown_is_shared(self):
        await self.cannot_enter(response(status=429))
        result=await self.feeds.reprice([fake.JUP])
        self.assertFalse(result.marks)
        self.assertEqual(len(self.calls),1)

    async def test_protective_sale_uses_unchanged_request(self):
        self.answers=[response(data=body(depth=1500,pool=fake.address(11)))]
        self.responses=[fake.reply(fake.build(fake.END,fake.START,True))]
        order=replace(fake.BUY,action='HARD_STOP',raw=fake.END,decimals=6)
        done=await self.checked(order)
        self.assertEqual(done.order,order)
        self.assertIsNone(done.reverse_minimum)
        self.assertEqual(len(self.calls),1)
        self.assertNotIn('cache-control',self.calls[0].headers)

    async def test_refresh_not_permitted_for_a_batch(self):
        with self.assertRaises(ValueError):
            await self.feeds.reprice([fake.JUP,fake.address(9)],entry=True)
        self.assertFalse(self.calls)

    async def test_late_result_cannot_extend_deadline(self):
        self.answers=[response()]
        async def slow_preflight(*args,**kwargs):
            self.now+=21
            return self.prepared
        self.preflight.side_effect=slow_preflight
        with self.assertRaisesRegex(Blocked,'Quote expired'):
            await self.checked()

    async def test_cancel(self):
        self.answers=[asyncio.CancelledError()]
        with self.assertRaises(asyncio.CancelledError):await self.checked()
        self.assertEqual(len(self.calls),1)
        self.preflight.assert_not_awaited()
