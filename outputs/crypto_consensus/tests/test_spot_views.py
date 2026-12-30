"""Read-only public teams and the separate wallet dashboard."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

from dashboard import server
from tests import test_server
from core.spot_research import Cue, Research, Team
from tests.test_spot_research import NOW, spot
from data.spot_teams import TEAM_IDS


class PublicViews(unittest.TestCase):
    def setUp(self):
        self.dir=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.req=test_server.ObservationHandlerTests()
        self.req.state=self.dir
        self.req.reader=server.handler(self.dir)

    def test_cannot_control_monitor(self):
        source=Mock()
        source.body.return_value=b'{"public":true}'
        http=server.handler(self.dir,source)
        status,headers,data=self.req.call("/api/teams?asset=elsewhere",reader=http)
        self.assertEqual(status,200)
        self.assertEqual(headers["Cache-Control"],"no-store")
        self.assertIn("connect-src 'self'",headers["Content-Security-Policy"])
        self.assertNotIn("Access-Control-Allow-Origin",headers)
        self.assertEqual(json.loads(data),dict(public=True))
        source.body.assert_called_once_with()
        for verb in ("POST","DELETE","PUT","OPTIONS","PATCH"):
            self.assertEqual(self.req.call("/api/teams",method=verb,reader=http)[0],501)
        for headers in ({"Sec-Fetch-Site":"cross-site"},{"Origin":"null"},{"Host":"not-local.invalid"}):
            self.assertEqual(self.req.call("/api/teams",reader=http,**headers)[0],403)
        self.assertEqual(self.req.call("/api/teams/extra",reader=http)[0],404)
        source.body.assert_called_once_with()
        source.start.assert_not_called()
        source.cycle.assert_not_called()
        self.assertEqual(list(self.dir.iterdir()),[])

    def test_no_public_reader_default_and_separate_assets(self):
        with patch("data.spot_public.PublicSpot.read",side_effect=AssertionError("No request")):
            status,_,data=self.req.call("/api/teams")
            self.assertEqual(status,200)
            self.assertEqual(json.loads(data),dict(state="offline",research=True,trading=False,teams=[]))
            for url,name in (("/","markets.html"),("/wallet","index.html"),("/markets","markets.html"),
                              ("/markets.js","markets.js"),("/markets.css","markets.css")):
                code,h,b=self.req.call(url)
                self.assertEqual(code,200)
                self.assertEqual(b,(server.WEB/name).read_bytes())
                self.assertIn("default-src 'none'",h["Content-Security-Policy"])
        self.assertEqual(self.req.call("/api/spot-order")[0],404)

    def test_dashboard_uses_no_control_or_third_party_endpoint(self):
        js=(server.WEB/"markets.js").read_text("utf8")
        html=(server.WEB/"markets.html").read_text("utf8")
        self.assertEqual(js.count("fetch("),1)
        self.assertIn("fetch('/api/teams'",js)
        for bad in ("innerHTML","outerHTML","navigator.sendBeacon","XMLHttpRequest","localStorage","eval(",
                    "document.cookie","sessionStorage","WebSocket(","/api/status"):
            self.assertNotIn(bad,js)
        self.assertNotRegex(html,r"<form|password|https?://")
        self.assertIn('href="/wallet"',html)
        for fragment in ("#agents","#history","#overview","#checks"):
            self.assertIn(fragment,js)
        self.assertIn("research",html.lower())

    def test_every_category_is_present_and_no_duplicate_research(self):
        r=Research()
        assets=[spot(k,minimum=5)for k in ("BTC","ETH","SOL","XRP","BNB","ARB","JUP","TAO","LINK",
                                           "GALA","ADA","LTC","DOGE","UNKNOWN","USDC")]
        z=r.review(assets,NOW)
        self.assertEqual(tuple(g["key"]for g in z["teams"]),TEAM_IDS)
        self.assertEqual([g["count"]for g in z["teams"]],[5]+[1]*10)
        self.assertEqual(z["above_min"],15)
        self.assertEqual(z["flagged"],0)
        self.assertTrue(z["research"])
        self.assertFalse(z["trading"])

    def test_budget_warning_persisted_at_observation_time(self):
        team=Team("networks")
        p=dict(symbol="ADAUSDT",passed=True,quote="USDT",at=NOW,ask=100,yes=11,min_order=5)
        market=spot("BTC",at=NOW)
        team._track({},[p],{"BTCUSDT":market},NOW)
        q=spot("ADA",at=NOW+923,bid=101,ask=102,minimum=1)
        btc=spot(at=NOW+926,bid=103,ask=104)
        summary=team._track({"ADAUSDT":q},[],{"BTCUSDT":btc},NOW+927)
        z=summary["recent"][0]
        self.assertEqual((z["minimum"],z["yes"]),(5,11))
        self.assertGreater(z["change"],0)
        self.assertLess(z["edge"],0)
        self.assertAlmostEqual(z["edge"],z["change"]-z["btc"])

    def test_mismatched_or_missing_exact_reference_has_no_edge(self):
        x=Cue("SOLUSDC",NOW,12,12)
        self.assertIsNone(x.summary(NOW)["edge"])
        self.assertFalse(Cue("SOLUSDC",NOW,12,12,btc_bid=10).valid(NOW))
        self.assertFalse(Cue("SOLUSDC",NOW,12,12,minimum=-1).valid(NOW))
        team=Team("majors")
        p=dict(symbol="SOLUSDC",passed=True,quote="USDC",at=NOW,ask=100,yes=11,min_order=5)
        team._track({},[p],{"BTCUSDT":spot()},NOW)
        self.assertIsNone(team.cues[-1].btc_ask)
