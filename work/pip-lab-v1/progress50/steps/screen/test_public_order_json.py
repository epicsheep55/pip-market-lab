"""Strict public response handling through the real request function using memory-only HTTP."""
import unittest
from decimal import Decimal, localcontext, InvalidOperation, getcontext
from email.utils import formatdate
import httpx
from data import market_checks as checks

class PublicResponses(unittest.IsolatedAsyncioTestCase):
    async def request(self,body,*,ok=False,quote=True):
        calls=[]
        async def handle(r):
            calls.append(r.method)
            return httpx.Response(200,headers={'date':formatdate(usegmt=True)},content=body)
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle),trust_env=False) as client:
            async def read():
                return await checks._request(client,'GET',checks.QUOTE if quote else checks.PRICE,ttl=60)
            if ok:
                v=await read()
            else:
                with self.assertRaises(checks.Unavailable) as exc:await read()
                self.assertTrue(str(exc.exception) in ('unavailable','invalid response','stale or invalid response','oversized response'))
                self.assertNotIn('example_value',str(exc.exception))
                v=None
            self.assertEqual(calls,['GET'])
            self.assertFalse(checks._COOL.get(client))
            return v

    async def test_order_checks_extra_fields(self):
        for token in (b'NaN',b'-Infinity',b'Infinity'):
            await self.request(b'{"example_value":['+token+b'],"priceImpact":0.25}')

    async def test_order_preserves_decimal(self):
        with localcontext() as ctx:
            ctx.prec=2
            item=await self.request(b'{"priceImpact":1.00000000000000000000000001,"remark":"NaN","n":9}',ok=True)
            self.assertEqual(item,dict(priceImpact=Decimal('1.00000000000000000000000001'),remark='NaN',n=9))
            self.assertIs(type(item["priceImpact"]),Decimal)
            self.assertEqual(getcontext().prec,2)

    async def test_deep_repeated_key(self):
        for data in (b'{"a":0,"a":1}',b'{"z":[{"a":1,"\\u0061":1}]}'):
            await self.request(data)
            await self.request(data,quote=False)

    async def test_out_of_range_exponent(self):
        for t in (False,True):
            with localcontext() as ctx:
                ctx.traps[InvalidOperation]=t
                before=ctx.flags.copy()
                await self.request(b'{"example_value":1e9999999999999999999999999999999}')
                self.assertEqual(ctx.flags,before)

    async def test_other_public_feed_type_unchanged(self):
        d=await self.request(b'{"x":0.0125}',quote=False,ok=True)
        self.assertIs(type(d['x']),float)
        self.assertEqual(d,{'x':0.0125})

    async def test_order_rejects_other_documents(self):
        for blob in [b'[]',b'null',b'',b'bad',b'{} {}',b'"text"',b'\xff',b'1.05']:
            await self.request(blob)

    async def test_size_bound(self):
        b=b'{"text":"' + b'q'*(checks._LIMIT-11)+b'"}'
        self.assertEqual(len(b),checks._LIMIT)
        self.assertEqual(len((await self.request(b,ok=True))['text']),len(b)-11)
        await self.request(b+b' ')
