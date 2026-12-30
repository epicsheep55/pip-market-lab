"""Offline tests. All replies, timings, and one-shot stores are invented in memory."""
from copy import deepcopy
from decimal import Decimal
from email.message import Message
from email.utils import formatdate
from io import BytesIO
from pathlib import Path
import sys
import unittest
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare as c
import visit as v


def deny_network(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.gethostbyname", "socket.sendto"}:
        raise RuntimeError("offline")


sys.addaudithook(deny_network)
SAMPLE, SOURCE_MS = v.sample()
T = ((SOURCE_MS // 3_600_000) + 1) * 3_600_000
DATE = formatdate(T / 1000, usegmt=True)
KEY = "d" * 64


def row(i=0):
    lead = SAMPLE[i]
    return dict(chainId="solana", dexId="raydium", pairAddress=lead["pool"],
                baseToken={"address": lead["mint"], "symbol": "DUMMY_LABEL"},
                quoteToken={"address": lead["quote_mint"]},
                liquidity={"usd": 30_000_000}, volume={"h24": 50_000},
                txns={"h24": {"buys": 3, "sells": 9}, "m5": {"buys": 0, "sells": 2}},
                pairCreatedAt=0, url="DUMMY_LINK", info={"description": "DUMMY_TEXT"})


def response(raw=b"[]", code=200, extra=()):
    h = Message()
    h["Content-Type"] = "application/json; charset=utf-8"
    h["Date"] = DATE
    for k, val in extra:
        h[k] = val
    return Mock(status=code, headers=h, read1=BytesIO(raw).read1)


def emulate(reader, guard=lambda: None, epoch=(T, T + 321, T + 345), ticks=(0, 321, 345)):
    return v.observe(SAMPLE, KEY, KEY, T, reader, guard, iter(epoch).__next__, iter(ticks).__next__)


class Identity(unittest.TestCase):
    def test_fixed_target(self):
        path = v.route(SAMPLE)
        self.assertEqual(v.digest(path.encode("ascii")), v.PATH_HASH)
        self.assertEqual(path.split("/")[-1].split(","), [r["mint"] for r in SAMPLE])
        self.assertEqual(len(SAMPLE), 20)
        with self.assertRaises(c.Reject):
            v.route(SAMPLE[::-1])

    def test_corrupt_source(self):
        for k, bad in (("mint", "not a mint"), ("mint", SAMPLE[2]["mint"]),
                       ("pool", SAMPLE[6]["mint"]), ("quote_mint", None),
                       ("tvl", "0"), ("volume_24h", "NaN")):
            altered = deepcopy(SAMPLE)
            altered[0][k] = bad
            with self.assertRaises(c.Reject):
                v.route(altered)

    def test_all(self):
        result = c.compare(SAMPLE, [row(i) for i in range(19, -1, -1)])
        self.assertEqual(result["counts"]["supported"], 20)
        self.assertEqual(result["counts"]["label_agrees"], 20)
        self.assertEqual(result["counts"]["both_m5"], 0)
        self.assertEqual([r["rank"] for r in result["leads"]], list(range(1, 21)))
        self.assertNotIn(b"DUMMY", v.encode(result))
        self.assertNotIn(SAMPLE[1]["mint"].encode(), v.encode(result))

    def test_mixed(self):
        records = [row(0), {"pairAddress": SAMPLE[0]["pool"]},
                   dict(row(1), chainId="Solana"), dict(row(2), baseToken=row(3)["baseToken"]),
                   dict(row(4), quoteToken=None), row(5), dict(row(6), pairAddress=SAMPLE[7]["pool"])]
        got = c.compare(SAMPLE, records)
        self.assertEqual([x["status"] for x in got["leads"][:8]],
                         ["duplicate_pool", "wrong_chain", "wrong_base", "missing_pool",
                          "wrong_quote", "exact", "missing_pool", "wrong_base"])
        self.assertTrue(got["leads"][6]["other_pool"])
        self.assertIsNone(got["leads"][0]["liquidity_ppm"])
        self.assertEqual(sum(got["counts"][k] for k in c.STATUSES), 20)

    def test_mint_is_not_an_alternate_pool(self):
        for address in set(c.QUOTES) | {r["mint"] for r in SAMPLE}:
            self.assertEqual(c.compare(SAMPLE, [dict(row(), pairAddress=address)])["counts"]["other_pool"], 0)

    def test_unknown_is_not_zero(self):
        for val in [None, True, -1, 10**15 + 1, "10", {}, []]:
            x = dict(row(), liquidity={"usd": val}, volume={"h24": 0}, txns=None)
            got = c.compare(SAMPLE, [x])
            self.assertIsNone(got["leads"][0]["liquidity_ppm"])
            self.assertEqual(got["leads"][0]["volume_ppm"], 0)
            self.assertEqual(got["counts"]["support_unknown"], 1)
            self.assertEqual(got["counts"]["supported"], 0)

    def test_threshold(self):
        half = Decimal(SAMPLE[0]["tvl"]) / 2
        for value, expected in [(half, 1), (half - Decimal("0.00000001"), 0)]:
            x = dict(row(), liquidity={"usd": value})
            self.assertEqual(c.compare(SAMPLE, [x])["counts"]["supported"], expected)
        self.assertEqual(c.ppm(Decimal("0.999999999999999999999999999999999999"), "1"), 999999)

    def test_bad_numbers_and_keys(self):
        for data in (b'{"a":2,"a":1}', br'[{"x":{"a":0,"\u0061":3}}]', b'[NaN]', b'[Infinity]',
                     b'[1e9999]', b'\xff', b'{', b'1' * 100, b'[' * 2500, b' ' * (c.LIMIT + 1)):
            with self.assertRaises(c.Reject):
                c.parse(data)

    def test_empty_vs_invalid(self):
        self.assertEqual(c.compare(SAMPLE, [])["counts"]["missing_pool"], 20)
        for records in ({}, [None], [{}], [row(), False], [row()] * 2001):
            with self.assertRaises(c.Reject):
                c.compare(SAMPLE, records)


class Transport(unittest.TestCase):
    def test_independent_reader_accepts_only_matching_synthetic_receipts(self):
        sys.path.insert(0, str(v.HERE / "independent"))
        import verify as review
        self.assertEqual(set(v.METHOD), review.METHOD)
        self.assertEqual(v.STOPS, review.STOPS)
        source = review.reference()
        for raw, rows in [(v.encode([row(0), row(1)]), 2), (b"[]", 0), (b"{}", None)]:
            report = emulate(lambda _: (raw, [DATE], ["1"]))
            verified = review.review(source, report, T, T + 1000)
            self.assertEqual(verified["rows"], rows)
            tampered = dict(report, approved=1)
            with self.assertRaises(ValueError):
                review.review(source, tampered, T, T + 1000)

    def test_issued_path_in_memory(self):
        conn = Mock()
        conn.getresponse.return_value = response(v.encode([row()]))
        with patch.object(v.http.client, "HTTPSConnection", return_value=conn) as create:
            with patch.object(v.ssl, "SSLContext"):
                report = emulate(v.fetch)
        self.assertEqual(report["status"], "measured")
        self.assertEqual(report["comparison"]["counts"]["exact"], 1)
        self.assertEqual(create.call_count, 1)
        self.assertEqual(create.call_args.args[0], "api.dexscreener.com")
        conn.request.assert_called_once_with("GET", v.route(SAMPLE),
            headers={"Accept": "application/json", "Accept-Encoding": "identity"})
        conn.close.assert_called_once()
        self.assertNotIn(b"DUMMY", v.encode(report))

    def test_no_fallback(self):
        for code in (204, 301, 302, 307, 308, 400, 401, 402, 403, 407, 418, 429, 451, 503):
            fake = response(code=code)
            reader = Mock(side_effect=lambda _: v.body(fake, v.tick() + 1000))
            result = emulate(reader)
            self.assertEqual(result["attempts"], 1)
            self.assertEqual(result["status"], "stopped")
            self.assertIsNone(result["comparison"])
            self.assertIsNone(result["transport"])
            self.assertEqual(reader.call_count, 1)

    def test_headers(self):
        bad = (("Content-Type", "application/json"), ("Location", "dummy"),
               ("WWW-Authenticate", "dummy"), ("Proxy-Authenticate", "dummy"),
               ("Retry-After", "3"), ("Refresh", "dummy"), ("RateLimit-Remaining", "0"),
               ("Content-Range", "dummy"), ("Content-Encoding", "gzip"),
               ("Transfer-Encoding", "other"), ("Content-Length", "1"),
               ("Content-Length", "2000001"))
        for pair in bad:
            with self.assertRaises(c.Reject):
                v.body(response(extra=[pair]), v.tick() + 1000)
        with self.assertRaises(c.Reject):
            v.body(response(extra=[("Content-Length", "2"), ("Transfer-Encoding", "chunked")]),
                   v.tick() + 1000)

    def test_oversize_and_timeout(self):
        with self.assertRaises(c.Reject):
            v.body(response(b"X" * (c.LIMIT + 1)), v.tick() + 1000)
        with self.assertRaises(c.Reject):
            v.body(response(), v.tick() - 1)

    def test_failure_keeps_no_text(self):
        for err in (OSError("DUMMY"), TimeoutError("DUMMY"), c.Reject("DUMMY"), ValueError("DUMMY")):
            reader = Mock(side_effect=err)
            got = emulate(reader)
            self.assertEqual(got["status"], "stopped")
            self.assertEqual(reader.call_count, 1)
            self.assertNotIn(b"DUMMY", v.encode(got))

    def test_cache(self):
        for age, origin, expected in [([], 0, 0), (["90"], -70, 90), (["7"], -21, 21),
                                      (["30"], -30, 30), ([], 5, 0)]:
            when = formatdate(T / 1000 + origin, usegmt=True)
            got = v.metadata([when], age, T, T + 500, T + 620, 500)
            self.assertEqual(got["effective_ms"], T - expected * 1000)
            if not age:
                self.assertIsNone(got["age_seconds"])

    def test_unverified_headers(self):
        for dates, ages in (([], []), ([DATE, DATE], []), ([DATE], ["1", "1"]), ([DATE], ["91"]),
                            ([DATE], ["-1"]), (["bad"], []),
                            ([formatdate(T / 1000 - 120, usegmt=True)], []),
                            ([formatdate(T / 1000 + 6, usegmt=True)], [])):
            with self.assertRaises(c.Reject):
                v.metadata(dates, ages, T, T + 5, T + 20, 5)

    def test_clock_mismatch(self):
        for sequence in [(0, 0, 30000), (0, 1999, 2000), (0, 321, 200), (0, -10, 345)]:
            got = emulate(lambda _: (b"[]", [DATE], []), ticks=sequence)
            self.assertEqual(got["status"], "stopped")
            self.assertIsNone(got["comparison"])

    def test_reserved_period(self):
        for minute in range(60):
            if 9 <= minute <= 22:
                reader = Mock()
                got = emulate(reader, epoch=(T + minute * 60_000,))
                self.assertEqual(got["attempts"], 0)
                self.assertEqual(got["reason"], "clock_window")
                reader.assert_not_called()
            else:
                v.window(T + minute * 60_000)

    def test_denial_interlock(self):
        for when in ([c.Reject("clock_busy")], [None, c.Reject("clock_denied")]):
            reader = Mock(return_value=(b"[]", [DATE], []))
            got = emulate(reader, guard=Mock(side_effect=when))
            self.assertEqual(got["status"], "stopped")
            self.assertIsNone(got["comparison"])
            self.assertEqual(reader.call_count, len(when) - 1)

    def test_claim_exhausts_success_and_failure(self):
        for result in [(b"[]", [DATE], []), OSError("DUMMY"), KeyboardInterrupt()]:
            store = {}
            def fake_save(name, obj):
                self.assertNotIn(name, store)
                store[name] = v.encode(obj)
                return v.digest(store[name])
            def fake_read(path):
                return store[path.name]
            def fake_reader(_):
                self.assertIn("Claim.json", store)
                if isinstance(result, BaseException):
                    raise result
                return result
            with patch.object(v, "save", side_effect=fake_save), patch.object(v, "read", side_effect=fake_read), \
                    patch.object(v, "used", side_effect=lambda: bool(store)), patch.object(v, "guard"), \
                    patch.object(v, "frozen", return_value=(SAMPLE, T)), patch.object(v, "now", return_value=T), \
                    patch.object(v, "fetch", side_effect=fake_reader) as reader, patch("builtins.print"):
                with self.assertRaises(c.Reject):
                    v.collect(KEY, "wrong")
                self.assertFalse(store)
                if isinstance(result, KeyboardInterrupt):
                    with self.assertRaises(KeyboardInterrupt):
                        v.collect(KEY, "--public-clear")
                else:
                    v.collect(KEY, "--public-clear")
                with self.assertRaises(c.Reject):
                    v.collect(KEY, "--public-clear")
                self.assertEqual(reader.call_count, 1)
                self.assertIn("Claim.json", store)
                self.assertEqual("Observation.json" in store, not isinstance(result, KeyboardInterrupt))


if __name__ == "__main__":
    v.runtime()
    unittest.main()
