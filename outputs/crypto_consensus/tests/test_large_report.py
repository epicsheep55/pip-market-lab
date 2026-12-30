"""A long pool list must be either complete or unavailable."""
import gzip
import json
import unittest

import httpx
from solders.pubkey import Pubkey
from core.models import Candidate
from data import feeds as f
from agents.risk import rug_issues

A = str(Pubkey.from_bytes(bytes([101]) * 32))  # Synthetic test mint.
B = "JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN"
PAIR = "So11111111111111111111111111111111111111112"
LINK = f"{f.RUG}/{A}/report"


def body(x, size=2_932_270):
    data = json.dumps(x, separators=(",", ":")).encode()
    return data.ljust(size)


class LargeReport(unittest.IsolatedAsyncioTestCase):
    async def lookup(self, buf, url=LINK, status=200, **headers):
        hits = []

        async def response(req):
            self.assertEqual(req.method, "GET")
            hits.append(req.url.host)
            return httpx.Response(status, content=buf, headers=headers)

        async with f.MarketFeeds(httpx.MockTransport(response)) as feeds:
            value, when, state = await feeds._fetch(url, 600)
            self.assertEqual(len(hits), 1)
            return value, when, state

    async def missing(self, buf, *args, **kwargs):
        value, at, state = await self.lookup(buf, *args, **kwargs)
        self.assertIsNone(value)
        self.assertIsNone(at)
        self.assertNotEqual(state, "OK")
        return state

    async def test_standard_limit(self):
        url = f"{f.DEX}/ignored"
        self.assertEqual((await self.lookup(body([], 2_000_000), url))[0], [])
        self.assertEqual(await self.missing(body([], 2_000_001), url), "oversized")

    async def test_exact_limit(self):
        for n in (2_000_000, 2_000_001, 2_932_270, 4_000_000):
            x = {"mint": A}
            got, at, state = await self.lookup(body(x, n))
            self.assertEqual(got, x)
            self.assertGreater(at, 0)
            self.assertEqual(state, "OK")
        self.assertEqual(await self.missing(body({"mint": A}, 4_000_001)), "oversized")

    async def test_compressed(self):
        b = gzip.compress(body({"mint": A}, 4_000_001))
        self.assertLess(len(b), 10_000)
        self.assertEqual(await self.missing(b, **{"content-encoding": "gzip"}), "oversized")

    async def test_non_routes(self):
        raw = body({"mint": A})
        for url in (LINK+"s", LINK+"/summary", LINK+"?page=2", LINK.replace("https:", "http:"),
                    LINK.replace("xyz/", "xyz.example/"), LINK.replace(A, "1"*32), LINK.replace(A, ".."),
                    f"{f.RUG}/{A}/{B}/report", LINK.replace(A, "x"*31), LINK.replace(A, "0"*44)):
            self.assertEqual(f._report_mint(url), "")
            self.assertEqual(await self.missing(raw, url), "oversized")

    async def test_wrong_token(self):
        for doc in (None, [], {}, {"mint": B}, {"mint": A+" "}):
            await self.missing(body(doc))

    async def test_document_integrity(self):
        start = b'{"mint":"' + A.encode() + b'","x":'
        for value in (b'{"a": 1, "a": 2}', b'NaN', b'-Infinity', b'1.0e10000',
                      b'{"a": 1', b'"\xff"', b'1}{}', b'null,"mint":"'+A.encode()+b'"'):
            await self.missing((start + value + b'}').ljust(2_100_000))

    async def test_strict_at_all_sizes(self):
        prefix = b'{"mint":"' + A.encode() + b'","x":'
        for bad in (b'1,"mint":"' + A.encode() + b'"', b'{"a":1,"a":2}',
                    b'{"a":1,"\\u0061":2}', b'NaN', b'Infinity', b'-Infinity',
                    b'-1e10000', b'0.5e9999', b'{"a": 1', b'"\xff"', b'1}{}'):
            raw = prefix + bad + b'}'
            for n in (len(raw), 2_000_000, 2_000_001):
                self.assertEqual(await self.missing(raw.ljust(n)), "invalid report")

    async def test_small_wrong_mint(self):
        for token in (None, B, A + " "):
            self.assertEqual(await self.missing(body({"mint": token}, 100)), "invalid report")

    async def test_numbers_and_pool_order(self):
        row = {"mint": A, "markets": [{"weight": 0.01}, {"weight": 1e-11}]}
        for size in (200, 2_000_000, 2_000_001):
            response, at, state = await self.lookup(body(row, size))
            self.assertEqual(state, "OK")
            self.assertEqual(row, response)

    async def test_no_authority_from_empty_report(self):
        for size in (100, 2_000_000, 2_000_001):
            row, at, state = await self.lookup(body({"mint": A}, size))
            self.assertEqual(state, "OK")
            c = Candidate(mint=A, symbol="SAMPLE", price=1, pair=PAIR, observed_at=at)
            a = f._audit(c, row, at)
            self.assertIsNone(a.mint_disabled)
            self.assertIsNone(a.freeze_disabled)
            self.assertIsNone(a.lp_locked_pct)
            self.assertFalse(a.contract_safe)
            self.assertTrue(rug_issues(a, at))

    async def test_ordinary_json_still_usable(self):
        for url in (f"{f.DEX}/latest", f"{f.RUG}/{A}/report/summary"):
            row, at, state = await self.lookup(body([{"sample": 42}], 100), url)
            self.assertEqual(row, [{"sample": 42}])
            self.assertEqual(state, "OK")

    async def test_container_limits(self):
        for data in (b'{'+b'{'*45_000, b'['*45_001, b','*220_001):
            self.assertEqual(await self.missing(data.ljust(2_050_000)), "invalid report")

    async def test_status_freshness(self):
        raw = body({"mint": A})
        for status in (401, 403, 429, 500):
            self.assertEqual(await self.missing(raw, status=status), f"HTTP {status}")
        self.assertEqual(await self.missing(raw, age="601"), "stale")
        self.assertEqual(await self.missing(raw, date="Wed, 09 Feb 2000 14:30:00 GMT"), "stale")

    async def test_end_of_list_is_audited(self):
        other = {"pubkey": B, "mintA": A, "mintB": PAIR,
                 "extra": {"liquidityHint": "f" * 1460}}
        q = {"pubkey": PAIR, "mintA": A, "mintB": B, "lp": {
            "lpLockedPct": 52, "lpLockedUSD": 52000, "lpUnlocked": 48000}}
        base = dict(mint=A, markets=[other]*1442+[q], token=dict(mintAuthority=None, freezeAuthority=None))
        c = Candidate(mint=A, symbol="SAMPLE", price=1, pair=PAIR, observed_at=1)
        for duplicate in (False, True):
            v = dict(base, markets=base["markets"]+([q] if duplicate else []))
            raw = body(v, 0)
            self.assertGreater(len(raw), 2_000_000)
            large, at, state = await self.lookup(raw)
            self.assertEqual(state, "OK")
            audited = f._audit(c, large, at)
            self.assertEqual(audited, f._audit(c, v, at))
            self.assertEqual(audited.lp_locked_pct, None if duplicate else 52)
            self.assertFalse(audited.contract_safe)
            self.assertIsNone(audited.top10_pct)
            self.assertTrue(rug_issues(audited, at))

    async def test_late_risk_retained(self):
        doc = dict(mint=A, token=dict(supply=200, mintAuthority=A, freezeAuthority=B, isInitialized=True),
                   tokenProgram=f.SPL, rugged=False, score_normalised=0,
                   filler="a"*2_600_000, risks=[dict(level="danger")])
        d, at, _ = await self.lookup(body(doc))
        c = Candidate(mint=A, symbol="SAMPLE", price=1, pair=PAIR, observed_at=1)
        a = f._audit(c, d, at)
        self.assertEqual(a, f._audit(c, doc, at))
        self.assertFalse(a.contract_safe)
        self.assertFalse(a.mint_disabled)
        self.assertFalse(a.freeze_disabled)


if __name__ == "__main__":
    unittest.main()
