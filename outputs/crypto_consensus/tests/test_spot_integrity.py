"""Conflicting revisions are unknown. A strictly newer quote may be used."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from decimal import localcontext
from itertools import permutations
import unittest

from data import spot_public as feed
from core.spot_research import Cue, Research
from tests.test_spot_public import ticker, market
from tests.test_spot_research import spot, NOW


def reader():
    obj = feed.PublicSpot()
    obj._markets = feed._markets({"symbols": [market(), market("ETH")]})
    return obj


class QuoteIntegrity(unittest.TestCase):
    def test_conflict_ignores_order_and_no_older_fallback(self):
        a, b = ticker(at=NOW), ticker(at=NOW, bidPrice="100.8")
        for packet in permutations((a, b, ticker(at=NOW-1))):
            data = reader()
            with self.assertRaises(ValueError):
                data._observations(list(packet), NOW)
            with self.assertRaises(ValueError):
                data._observations([a], NOW+90)
            newer = ticker(at=NOW+1)
            self.assertEqual(data._observations([newer], NOW+90)[0].at, NOW+1)

    def test_strictly_newer_wins_and_identical_duplicates_are_harmless(self):
        a, b = ticker(at=NOW), ticker(at=NOW, bidQty="3")
        for packet in permutations((a, b, ticker(at=NOW+1), ticker(at=NOW+1))):
            self.assertEqual(reader()._observations(list(packet),NOW+3)[0].at, NOW+1)
        self.assertEqual(len(reader()._observations([a, a], NOW)), 1)

    def test_scope_and_expiry(self):
        data = reader()
        one = ticker(at=NOW)
        answer = data._observations([one, ticker(at=NOW, count=200), ticker("ETHUSDT",NOW)], NOW)
        self.assertEqual([r.base for r in answer], ["ETH"])
        self.assertIn("BTCUSDT", data._conflicts)
        data._observations([ticker(at=NOW+130)], NOW+130)
        self.assertFalse(data._conflicts)

    def test_previous_depth_revision_is_quarantined_across_blank_polls(self):
        reference = spot(at=NOW+915)
        alt = spot("ADA",at=NOW+915)
        changes = dict(price=102, bid=95, ask=110, bid_usd=500, ask_usd=600,
                       pct24=.125, volume=950, trades=253, high=122, low=89, vwap=97, minimum=2)
        for field, value in changes.items():
            with self.subTest(field=field), ThreadPoolExecutor(max_workers=3) as workers:
                self.assertNotEqual(getattr(alt, field),value)
                r = Research()
                r.review([reference, alt], NOW+915,workers)
                r.teams["networks"].cues = [Cue(alt.symbol, NOW, 100, 10)]
                with self.assertRaises(ValueError):
                    r.review([replace(alt, **{field:value})],NOW+920,workers)
                r.review([reference], NOW+921,workers)
                blocked = r.review([alt,reference], NOW+923,workers)
                self.assertEqual(blocked["omissions"], 1)
                self.assertIsNone(r.teams["networks"].cues[0].bid)
                r.review([replace(alt,at=NOW+916), reference], NOW+924,workers)
                self.assertEqual(r.teams["networks"].cues[0].bid, alt.bid)

    def test_direct_conflict_requires_newer_time_in_both_orders(self):
        original = spot(at=NOW)
        for args in permutations([original,replace(original, bid_usd=3.75)]):
            r = Research()
            with self.assertRaises(ValueError):
                r.review(args,NOW)
            with self.assertRaises(ValueError):
                r.review([original],NOW+1)
            self.assertEqual(r.review([replace(original,at=NOW+1)],NOW+2)["coins"],1)

    def test_identical_replay_after_valid_quote_not_a_new_momentum_sample(self):
        original = spot(at=NOW)
        engine = Research()
        engine.review([original],NOW)
        engine.review([original],NOW+10)
        self.assertEqual(len(engine.teams['majors'].history[original.symbol]),1)

    def test_exact_boundary_and_one_tick_below(self):
        with localcontext() as c:
            c.prec = 5
            self.assertEqual(feed._quote_amount('0.00015','1200000'),180)
        for cut in [1,12,25,100,180,500,5000,5000000,10000000]:
            n=str(cut-1)+'.99999999999999999999'
            self.assertLess(feed._quote_amount(n),cut)
            self.assertEqual(feed._quote_amount(str(cut)),cut)
            self.assertGreaterEqual(feed._quote_amount(str(cut)+'.00000000001'),cut)

    def test_raw_inputs_only_round_once(self):
        data=reader()
        p=data._observations([ticker(at=NOW,quoteVolume='4999999.9999999999',
            bidPrice='0.00015',bidQty='1200000')], NOW)[0]
        self.assertLess(p.volume,5000000)
        self.assertEqual(p.bid_usd,180.)

    def test_order_minimum_cannot_round_down_to_ticket(self):
        for raw, relation in (('0.82','exact'),('0.820000000000000000001','above')):
            amount=feed._minimum([{'filterType':'NOTIONAL','minNotional':raw}])
            if relation=='above':
                self.assertGreater(amount,.82)
            else:
                self.assertEqual(amount,.82)

    def test_veto_and_wallet_isolation(self):
        z=Research().review([spot(at=NOW)],NOW)
        self.assertTrue(z['research'])
        self.assertFalse(z['trading'])
        self.assertEqual(z['flagged'],0)

    def test_conflicting_catalog_minimum_fails_closed(self):
        first=market()
        alt=market(filters=[{"filterType":"MIN_NOTIONAL","minNotional":"0.50"}])
        for items in permutations([first,alt,market("ETH")]):
            self.assertEqual(set(feed._markets({"symbols":list(items)})),{"ETHUSDT"})
        self.assertEqual(set(feed._markets({"symbols":[first,first]})),{"BTCUSDT"})

    def test_failed_direct_packet_preserves_the_same_high_watermark_in_any_order(self):
        a=spot(at=NOW); b=replace(a,ask_usd=10.0); c=replace(a,at=NOW+1)
        for packet in permutations([a,b,c]):
            state=Research()
            with self.assertRaises(ValueError):
                state.review(packet,NOW+2)
            with self.assertRaises(ValueError):
                state.review([a],NOW+3)
            self.assertEqual(state.review([c],NOW+4)['coins'],1)

    def test_numeric_json_preserves_precision_at_turnover_boundary(self):
        from unittest.mock import patch
        import json
        import httpx
        from contextlib import contextmanager

        raw=json.dumps([ticker(at=NOW, quoteVolume="BOUNDARY")])
        self.assertEqual(raw.count('"BOUNDARY"'), 1)
        raw=raw.replace('"BOUNDARY"','4999999.9999999999')
        @contextmanager
        def reply(*args,**kwargs):
            obj=httpx.Response(200,headers={"content-type":"application/json"},content=raw.encode())
            try:
                yield obj
            finally:
                obj.close()
        with patch.object(feed.httpx, "stream",reply):
            parsed=feed._download(feed._TICKERS,feed._TICKER_LIMIT,NOW)
        from decimal import Decimal
        self.assertEqual(parsed[0]["quoteVolume"], Decimal("4999999.9999999999"))
        spot=reader()._observations(parsed,NOW)[0]
        self.assertLess(spot.volume,5000000)

    def test_extreme_decimal_does_not_hide_an_unrelated_symbol(self):
        from contextlib import closing, contextmanager
        import json
        from unittest.mock import patch
        import httpx
        packet = json.dumps([ticker(at=NOW), ticker("ETHUSDT", NOW)])
        for value in ("1e9999999999999999999", "-1e-999999", "NaN", "-100.00000000000001" + "0"*90):
            raw = packet.replace('"-4.250"', value, 1)
            @contextmanager
            def reply(*args, **kwargs):
                with closing(httpx.Response(200, headers={"Content-Type":"application/json"},
                                            content=raw.encode())) as response:
                    yield response
            with patch.object(feed.httpx, "stream", reply):
                data = feed._download(feed._TICKERS, feed._TICKER_LIMIT, NOW)
            self.assertEqual([s.symbol for s in reader()._observations(data, NOW)], ["ETHUSDT"])

    def test_ambiguous_json_gets_a_bounded_cooldown(self):
        from contextlib import closing, contextmanager
        from unittest.mock import patch
        import httpx
        @contextmanager
        def reply(*args, **kwargs):
            with closing(httpx.Response(200, headers={"Content-Type":"application/json"},
                                        content=b'[{"bidPrice":"1","bidPrice":"2"}]')) as response:
                yield response
        state = reader()
        state._expires = NOW + 60
        with patch.object(feed.httpx, "stream", reply):
            with self.assertRaises(feed.PublicError):
                state.read(NOW)
            self.assertGreaterEqual(state.retry_at, NOW + 300)
            with self.assertRaisesRegex(feed.PublicError, "cooling down"):
                state.read(NOW + 5)

    def test_impossible_return_cannot_round_to_the_allowed_boundary(self):
        from decimal import Decimal
        for bad in ("-100.00000000000000001", Decimal("-100.00000000000000001"),
                    Decimal("-1e-400"), Decimal("1e-400")):
            with self.assertRaises(ValueError):
                feed._number(bad, percent=True)
        for ok in (-100, 0, "-0.000", Decimal("-100.00000")):
            self.assertEqual(feed._number(ok, percent=True), float(ok))

    def test_inconsistent_permissions_and_identity_are_never_selected(self):
        for conflict in (market(status="HALT"), market(isSpotTradingAllowed=False),
                         market(baseAsset="B"), market(quoteAsset="USDC")):
            for items in permutations([market(), conflict, market("ETH")]):
                self.assertEqual(set(feed._markets({"symbols": list(items)})), {"ETHUSDT"})

    def test_percent_and_price_range_checked_before_revisions(self):
        ok = spot()
        for bad in (replace(ok, vwap=150), replace(ok, vwap=50), replace(ok, price=150),
                    replace(ok, price=50), replace(ok, pct24=-100.01)):
            for packet in ([ok, bad], [bad, ok]):
                self.assertEqual(Research().review(packet, NOW)["coins"], 1)

    def test_malformed_tally_types_never_create_cues(self):
        from core.spot_research import _checked
        from tests.test_spot_panel import panel
        from unittest.mock import patch
        valid = panel()
        self.assertTrue(_checked(valid))
        for each in ({"waiting": False}, {"yes": float(valid["yes"])}, {"waiting": 0.0}):
            malformed = valid | each
            with self.assertRaises(ValueError):
                _checked(malformed)
            s = Research()
            with patch("core.spot_research.evaluate", return_value=malformed):
                with self.assertRaises(ValueError):
                    s.review([spot()], NOW)
            self.assertEqual(s.teams["majors"].cues, [])

    def test_conflict_with_no_remaining_rows_invalidates_momentum_history(self):
        manager = Research()
        coin = spot()
        symbol = coin.symbol
        manager.review([coin], NOW)
        self.assertIn(symbol, manager.teams["majors"].history)
        with self.assertRaises(ValueError):
            manager.review([replace(coin, bid=99)], NOW + 65)
        self.assertNotIn(symbol, manager.teams["majors"].history)
        manager.review([replace(coin, at=NOW + 130)], NOW + 130)
        self.assertEqual(manager.teams["majors"].history[symbol], ((NOW + 130, coin.price),))

    def test_failed_read_does_not_permit_clock_rollback(self):
        s = Research()
        a = spot("ADA", at=NOW - 100)
        s.review([spot(), a], NOW)
        with self.assertRaises(ValueError):
            s.review([spot(bid=99)], NOW + 65)
        with self.assertRaisesRegex(ValueError, "Clock changed"):
            s.review([replace(a, bid=99)], NOW + 10)
        self.assertEqual(s.review([spot(at=NOW + 70)], NOW + 70)["cycle"], 2)

    def test_all_failed_panels_do_not_consume_follow_up(self):
        from unittest.mock import patch
        with ThreadPoolExecutor(max_workers=4) as pool:
            for executor in (None, pool):
                q = Research()
                pending = Cue("BTCUSDT", NOW - 940, 100, 10)
                q.teams["majors"].cues = [pending]
                with patch("core.spot_research.evaluate", side_effect=ValueError):
                    with self.assertRaises(ValueError):
                        q.review([spot(bid=101, ask=102)], NOW, executor)
                self.assertIsNone(q.last)
                self.assertEqual(q.sequence, 0)
                self.assertEqual(q.teams["majors"].cues, [pending])
                self.assertTrue(all(not t.history and t.rounds == 0 for t in q.teams.values()))
                q.review([spot(at=NOW + 1, bid=98, ask=100)], NOW + 1, executor)
                self.assertEqual(q.teams["majors"].cues[0].bid, 98)

    def test_category_isolation_during_incomplete_review(self):
        from unittest.mock import patch
        from core.spot_research import evaluate
        def fail_one(s, *args, **kwargs):
            if s.base == "BTC":
                raise ValueError
            return evaluate(s, *args, **kwargs)
        q = Research()
        pending = Cue("BTCUSDT", NOW - 940, 100, 10)
        q.teams["majors"].cues = [pending]
        with patch("core.spot_research.evaluate", side_effect=fail_one):
            out = q.review([spot(), spot("JUP")], NOW)
        self.assertEqual((out["coins"], out["faults"]), (1, 1))
        self.assertEqual(q.teams["majors"].rounds, 0)
        self.assertEqual(q.teams["defi"].rounds, 1)
        self.assertEqual(q.teams["majors"].cues, [pending])

    def test_market_floor_does_not_accept_rounded_downside(self):
        for raw, floor in (("-4.00000000000000001", -4), ("-3.500000000000000001", -3.5)):
            x = ticker(at=NOW, priceChangePercent=raw)
            y = ticker(at=NOW, priceChangePercent=str(floor))
            self.assertLess(reader()._observations([x], NOW)[0].pct24, floor)
            self.assertEqual(reader()._observations([y], NOW)[0].pct24, floor)
            for packet in ([x, y], [y, x]):
                with self.assertRaises(ValueError):
                    reader()._observations(packet, NOW)

    def test_numeric_outliers_at_machine_precision(self):
        from decimal import Decimal
        for raw in (Decimal("1.00000000000000001e32"), Decimal("9.99999999999999999e-33")):
            with self.assertRaises(ValueError):
                feed._number(raw)
        for ok in (Decimal("1e32"), Decimal("1e-32")):
            self.assertEqual(feed._number(ok), float(ok))
