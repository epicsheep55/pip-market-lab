"""All network I/O is replaced with in-memory responses."""
from contextlib import contextmanager
from dataclasses import FrozenInstanceError, astuple
from email.utils import formatdate
import gzip
import unittest
from unittest.mock import patch

import httpx

from data import spot_public as spot


NOW = 1_800_000_000


def market(base="BTC", quote="USDT", **changes):
    return {
        "baseAsset": base, "quoteAsset": quote, "symbol": base + quote,
        "status": "TRADING", "isSpotTradingAllowed": True,
        "filters": [{"filterType": "NOTIONAL", "minNotional": "5.00000000"}],
        **changes,
    }


def ticker(symbol="BTCUSDT", at=NOW, **changes):
    return {
        "symbol": symbol, "closeTime": round(at * 1000),
        "lastPrice": "100", "priceChangePercent": "-4.250", "count": 53,
        "quoteVolume": "10050.75", "volume": "99.42",
        "bidPrice": "99.5", "bidQty": "2", "askPrice": "101", "askQty": "3.5",
        "highPrice": "110", "lowPrice": "90", "weightedAvgPrice": "101.25",
        **changes,
    }


def info(*rows):
    return httpx.Response(200, json={"symbols": rows or [market()]})


def prices(*rows):
    return httpx.Response(200, json=rows or [ticker()])


def compressed(reply):
    payload = gzip.compress(reply.content)
    return httpx.Response(
        200, stream=httpx.ByteStream(payload),
        headers={"Content-Type": "application/json; charset=UTF-8", "Content-Encoding": "gzip",
                 "Content-Length": str(len(payload))},
    )


class PublicSpotTests(unittest.TestCase):
    def setUp(self):
        self.queue = []
        self.clock = self.enterContext(patch.object(spot, "time"))
        self.clock.time.return_value = NOW
        self.clock.monotonic.return_value = 0.0
        self.stream = self.enterContext(patch.object(httpx, "stream", side_effect=self._response))
        self.reader = spot.PublicSpot()

    @contextmanager
    def _response(self, *args, **kwargs):
        reply = self.queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        self.clock.monotonic.return_value += reply.extensions.get("duration", 0.0)
        try:
            yield reply
        finally:
            reply.close()

    def test_fixed_public_gets_units_and_immutability(self):
        self.queue.extend([info(), prices(ticker(at=NOW - .123))])
        result = self.reader.read(NOW)
        self.assertIsInstance(result, tuple)
        (row,) = result
        self.assertEqual(astuple(row), (
            "BTCUSDT", "BTC", "USDT", 100, -4.25, 10050.75, 53, 99.5, 101,
            199, 353.5, 110, 90, 101.25, NOW - .123, 5,
        ))
        with self.assertRaises(FrozenInstanceError):
            row.volume = 0
        host = "https://data-api.binance.vision/api/v3/"
        self.assertEqual([item.args for item in self.stream.call_args_list], [
            ("GET", host + "exchangeInfo?permissions=SPOT&showPermissionSets=false"),
            ("GET", host + "ticker/24hr?type=FULL"),
        ])
        for request in self.stream.call_args_list:
            opts = request.kwargs
            self.assertFalse(opts["trust_env"])
            self.assertFalse(opts["follow_redirects"])
            self.assertEqual(opts["headers"], {"Accept": "application/json", "Accept-Encoding": "gzip, identity"})
            self.assertTrue(0 < opts["timeout"].connect <= 6)
            self.assertTrue(0 < opts["timeout"].read <= 6)
            self.assertIsNone(opts.get("auth"))
            self.assertIsNone(opts.get("cookies"))

    def test_metadata_and_ticker_cadence(self):
        self.queue.extend([info(), prices(), prices(ticker(at=NOW + 60)),
                           prices(ticker(at=NOW + 3539)), info(market("B")), prices(ticker("BUSDT", NOW + 3600))])
        self.reader.read(NOW)
        for now in (NOW - 1, NOW, NOW + 59.999):
            with self.assertRaises(spot.PublicError) as caught:
                self.reader.read(now)
            self.assertEqual(caught.exception.retry_at, NOW + 60)
        self.assertEqual(self.stream.call_count, 2)
        self.reader.read(NOW + 60)
        self.reader.read(NOW + 3539)
        self.assertEqual(self.stream.call_count, 4)
        self.assertEqual(self.reader.read(NOW + 3600)[0].base, "B")
        self.assertEqual(self.stream.call_count, 6)

    def test_slow_metadata_and_rate_limit_use_actual_request_and_receipt_times(self):
        catalog = info()
        catalog.extensions["duration"] = 12.5
        limited = httpx.Response(429, headers={"Retry-After": "750"}, extensions={"duration": 3})
        self.queue.extend([catalog, prices(), limited])
        self.reader.read(NOW)
        self.assertEqual(self.reader.retry_at, NOW + 72.5)
        with self.assertRaises(spot.PublicError):
            self.reader.read(NOW + 60)
        self.assertEqual(self.stream.call_count, 2)
        with self.assertRaises(spot.PublicError) as caught:
            self.reader.read(NOW + 72.5)
        self.assertEqual(caught.exception.retry_at, NOW + 72.5 + 3 + 750)

    def test_both_quotes_safe_symbols_and_minimums(self):
        rows = [
            market(), market(quote="USDC", filters=[{"filterType": "MIN_NOTIONAL", "minNotional": "10"}]),
            market("测试1", filters=[]), market("1INCH", filters=[{"filterType": "NOTIONAL", "minNotional": "nan"}]),
            market("X", filters=[{"filterType": "NOTIONAL", "minNotional": "2"},
                                 {"filterType": "MIN_NOTIONAL", "minNotional": "3"}]),
            market("Y", status="BREAK"), market("Z", isSpotTradingAllowed=False),
            market("A", isSpotTradingAllowed=1), market("E", quote="BTC"),
            market("M", symbol="NUSDT"), market("USDT"), market("a" * 33),
            market("A/B"), market("<script>"), market("\u202eABC"), market("C\n"), market("D\0"),
        ]
        self.queue.extend([info(*rows), prices(*(ticker(r["symbol"]) for r in rows), ticker("NOINFOUSDT"))])
        self.assertEqual({s.symbol: s.minimum for s in self.reader.read(NOW)}, {
            "BTCUSDT": 5, "BTCUSDC": 10, "测试1USDT": None, "1INCHUSDT": None, "XUSDT": 3,
        })

    def test_freshness_boundaries_and_latest_valid_duplicate(self):
        rows = [market(c) for c in "ABCDE"]
        self.queue.extend([info(*rows), prices(
            ticker("AUSDT", NOW - 120), ticker("BUSDT", NOW),
            ticker("CUSDT", NOW - 120.001), ticker("DUSDT", NOW + .001),
            ticker("EUSDT", NOW - 10), ticker("EUSDT", NOW - 1),
            ticker("EUSDT", NOW - 3), ticker("EUSDT", NOW, askQty=0),
            ticker("UNLISTEDUSDT", NOW - 1000),
        )])
        self.assertEqual({s.base: s.at for s in self.reader.read(NOW)},
                         {"A": NOW - 120, "B": NOW, "E": NOW - 1})
        self.assertEqual(self.reader.stale_count, 2)

    def test_bad_rows_skipped_without_losing_other_markets(self):
        invalid = [
            {"bidPrice": "0"}, {"askPrice": "99.5"}, {"askPrice": "98"}, {"askQty": "0"},
            {"bidQty": "NaN"}, {"bidQty": 1e308}, {"priceChangePercent": "-101"},
            {"priceChangePercent": "0_1"}, {"lastPrice": "-1"}, {"lastPrice": "inf"},
            {"quoteVolume": 0}, {"quoteVolume": True}, {"lastPrice": {}},
            {"weightedAvgPrice": "999"}, {"highPrice": "99"}, {"lowPrice": "101"},
            {"count": False}, {"count": 1.1}, {"count": -1}, {"count": 0},
            {"closeTime": "1800000000000"}, {"closeTime": True}, {"closeTime": None},
        ]
        rows = [market(str(i)) for i in range(len(invalid))]
        ticks = [ticker(r["symbol"], **bad) for r, bad in zip(rows, invalid)]
        self.queue.extend([info(None, {}, *rows, market()), prices(
            None, {}, {"symbol": []}, *ticks, ticker(priceChangePercent="0.000"),
        )])
        (valid,) = self.reader.read(NOW)
        self.assertEqual((valid.base, valid.pct24), ("BTC", 0))

    def test_large_list_includes_late_active_pair(self):
        rows = [market(str(i), status="HALT") for i in range(3800)]
        self.queue.extend([compressed(info(*rows, market())),
                           compressed(prices(*(ticker(r["symbol"]) for r in rows), ticker()))])
        self.assertEqual([s.symbol for s in self.reader.read(NOW)], ["BTCUSDT"])

    def test_barriers_honored_without_redirects_retries_or_error_body_leaks(self):
        for status, delay in ((301, 300), (401, 86400), (403, 86400), (451, 86400),
                              (418, 259200), (429, 300), (503, 300)):
            with self.subTest(status=status):
                reader = spot.PublicSpot()
                self.stream.reset_mock()
                self.queue.append(httpx.Response(status, text="private body", headers={
                    "Location": "https://example.invalid", "Retry-After": "bad",
                }))
                with self.assertRaises(spot.PublicError) as caught:
                    reader.read(NOW)
                self.assertIn(str(status), str(caught.exception))
                self.assertNotIn("private", str(caught.exception))
                self.assertEqual(caught.exception.retry_at, NOW + delay)
                with self.assertRaises(spot.PublicError):
                    reader.read(NOW + delay - 1)
                self.assertEqual(self.stream.call_count, 1)

    def test_retry_after_header_seconds_and_http_date_and_recovery(self):
        for header in ("900", formatdate(NOW + 900, usegmt=True)):
            with self.subTest(header=header):
                reader = spot.PublicSpot()
                self.queue.extend([info(), httpx.Response(429, headers={"Retry-After": header}),
                                   prices(ticker(at=NOW + 900))])
                with self.assertRaises(spot.PublicError) as caught:
                    reader.read(NOW)
                self.assertEqual(caught.exception.retry_at, NOW + 900)
                with self.assertRaises(spot.PublicError):
                    reader.read(NOW + 899)
                self.assertEqual(reader.read(NOW + 900)[0].symbol, "BTCUSDT")
                self.assertFalse(self.queue)

    def test_bad_metadata_stops_before_ticker_and_malformed_response_cools_down(self):
        for reply in (
            httpx.ReadTimeout("private transport details"), httpx.Response(200, text="private html"),
            httpx.Response(200, content=b"{private", headers={"Content-Type": "application/json"}),
            httpx.Response(200, json={"symbols": []}), httpx.Response(200, json={"symbols": True}),
            httpx.Response(200, json={}, headers={"Content-Length": str(spot._INFO_LIMIT + 1)}),
            httpx.Response(200, headers={"Content-Encoding": "gzip", "Content-Type": "application/json"},
                           stream=httpx.ByteStream(b"invalid gzip")),
            httpx.Response(200, headers={"Content-Encoding": "br", "Content-Type": "application/json"},
                           stream=httpx.ByteStream(info().content)),
        ):
            with self.subTest(reply=reply):
                reader = spot.PublicSpot()
                self.stream.reset_mock()
                self.queue.append(reply)
                with self.assertRaises(spot.PublicError) as caught:
                    reader.read(NOW)
                self.assertNotIn("private", str(caught.exception))
                self.assertEqual(caught.exception.retry_at, NOW + 300)
                with self.assertRaises(spot.PublicError):
                    reader.read(NOW + 299)
                self.assertEqual(self.stream.call_count, 1)

    def test_stale_and_bad_snapshots_never_return_prior_prices(self):
        self.queue.extend([info(), prices(), prices(ticker(at=NOW - 181)),
                           httpx.Response(200, json={"code": -1000}), httpx.Response(200, json=[])])
        self.reader.read(NOW)
        for elapsed in (60, 360, 660):
            with self.assertRaises(spot.PublicError) as caught:
                self.reader.read(NOW + elapsed)
            self.assertEqual(caught.exception.retry_at, NOW + elapsed + 300)
            if elapsed == 60:
                self.assertEqual(self.reader.stale_count, 1)

    def test_stream_without_content_length_is_bounded(self):
        raw = prices().content
        self.queue.extend([info(), httpx.Response(200, headers={"Content-Type": "application/json"},
                                                  stream=httpx.ByteStream(raw))])
        with patch.object(spot, "_TICKER_LIMIT", len(raw) - 1), self.assertRaises(spot.PublicError):
            self.reader.read(NOW)
        self.assertEqual(self.reader.retry_at, NOW + 300)

    def test_compressed_size_does_not_bypass_decoded_limit(self):
        reply = compressed(prices(*[ticker()] * 500))
        self.assertLess(int(reply.headers["Content-Length"]), 65536)
        self.queue.extend([info(), reply])
        with patch.object(spot, "_TICKER_LIMIT", 65536), self.assertRaises(spot.PublicError):
            self.reader.read(NOW)
        self.assertEqual(self.reader.retry_at, NOW + 300)

    def test_slow_transfer_aborts_and_cools_down(self):
        catalog = info()
        catalog.extensions["duration"] = 21
        self.queue.append(catalog)
        with self.assertRaises(spot.PublicError):
            self.reader.read(NOW)
        self.assertEqual(self.stream.call_count, 1)
        self.assertEqual(self.reader.retry_at, NOW + 321)

    def test_invalid_clock_cannot_bypass_cooldown(self):
        for value in (True, float("nan"), float("inf"), -1, None, "bad"):
            with self.assertRaises(spot.PublicError):
                self.reader.read(value)
        self.stream.assert_not_called()
