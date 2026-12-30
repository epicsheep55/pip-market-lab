"""Inert decision tapes, a local request handler and the shipped UI. No network access."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agents.strength import ORIGINAL
from core.storage import fingerprint
from dashboard import approval_prices as ap
from dashboard.server import _scan
from tests import test_server, test_ui_next
from tests.test_approval_archive import passed
from tests.test_observations import NOW, OTHER, T, decision, encoded


def sample(row, **changes):
    ev = row["evidence"] | {"dex_id": "pumpswap", "quote_mint": "D"*43} | changes
    return {"roster": ORIGINAL, **row, "evidence": ev, "evidence_hash": fingerprint(ev)}


def tick(delay, price, **kwargs):
    return sample(decision(at=T+2+delay, price=price, market=0, wallets=0, **kwargs))


class ApprovalPath(unittest.TestCase):
    def setUp(self):
        self.state = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.state / "decisions.jsonl"
        (self.state / "decisions.3.jsonl").write_bytes(encoded(sample(passed())) + b"\n")

    def report(self, *rows, now=NOW):
        self.path.write_bytes(b"".join(encoded(r)+b"\n" for r in rows))
        body = ap.prices_after_approval(self.state, _scan, now)
        self.assertEqual(len(body["rows"]), 1)
        for text in ("private", "evidence", "pool", "wallet", "creator", "quotes", "votes"):
            self.assertNotIn(text, json.dumps(body))
        return body["rows"][0]

    def test_review_time_anchor_first_negative_price_and_exact_instrument(self):
        row = self.report(tick(299, 10), tick(329, 8), tick(302, 3, pool=OTHER),
                          sample(tick(301, 30), quote_mint=OTHER), tick(303, 1),
                          tick(305, 9), tick(900, 4), tick(3600, 2))
        self.assertEqual([m["change_pct"] for m in row["marks"]], [-50, 100, 0])
        self.assertEqual(row["marks"][0]["elapsed"], 303)
        self.assertEqual(row["sample"], {"count": 4, "low": -50., "high": 400.})

    def test_do_not_publish_early_or_backfill_from_late_prices(self):
        waiting = self.report(tick(300, 1), tick(900, 2), now=T+2+359)
        self.assertEqual([p["state"] for p in waiting["marks"]], ["pending"]*3)
        self.assertIsNone(waiting["sample"])
        after = self.report(tick(358, 2), tick(360, 4), tick(361, 1), tick(899, 9), tick(1000, 2))
        self.assertEqual([p["state"] for p in after["marks"]], ["missing"]*3)

    def test_conflicting_price_cannot_be_replaced_by_a_later_win(self):
        row = self.report(tick(300, 1), tick(300, 3), tick(310, 4), tick(930, 1), tick(930, 1))
        self.assertEqual([p["state"] for p in row["marks"]], ["conflict", "observed", "missing"])
        self.assertIsNone(row["sample"])
        self.assertEqual(self.report(tick(302, 1), tick(302, 1))["sample"]["count"], 1)

    def test_exclude_partial_unverified_or_nonlive_record(self):
        self.report(tick(310, 3) | {"evidence_hash": "a"*64}, tick(305, 4) | {"mode": "paper"},
                    tick(315, 1) | {"roster": "missing"}, tick(317, 1) | {"price": 3})
        with self.path.open("ab") as out:
            out.write(encoded(tick(301, 100)))
        row = ap.prices_after_approval(self.state, _scan, NOW)["rows"][0]
        self.assertEqual(row["sample"], {"count": 0})
        self.assertEqual([p["state"] for p in row["marks"]], ["missing"]*3)

    def test_unverified_approval_and_ambiguous_key_are_excluded(self):
        for r in (sample(passed(yes=11)), sample(passed(reference_only=True)),
                  sample(passed(entered=True)), sample(passed(vetoes=["MACRO_CHIEF"]))):
            (self.state / "decisions.3.jsonl").write_bytes(encoded(r)+b"\n")
            self.assertEqual(ap.prices_after_approval(self.state, _scan, NOW)["rows"], [])
        self.path.write_bytes(encoded(sample(passed())) + b"\n" +
                              encoded(sample(passed(), pair=OTHER)) + b"\n")
        self.assertEqual(ap.prices_after_approval(self.state, _scan, NOW)["rows"], [])

    @patch("dashboard.server.prices_after_approval", return_value={"rows": []})
    def test_activity_is_only_read_on_demand_and_get_is_loopback_only(self, collect):
        client = test_server.ObservationHandlerTests()
        client.setUp()
        self.addCleanup(client.doCleanups)
        path = "/api/approval-prices"
        for route in ("/api/status", "/api/market", "/api/decisions"):
            self.assertEqual(client.call(route)[0], 200)
        self.assertEqual(client.call(path, Host="example.invalid")[0], 403)
        self.assertEqual(client.call(path, **{"Sec-Fetch-Site": "cross-site"})[0], 403)
        self.assertEqual(client.call(path, "POST")[0], 501)
        collect.assert_not_called()
        for _ in range(2):
            code, headers, body = client.call(path)
            self.assertEqual(code, 200)
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertEqual(json.loads(body), {"rows": []})
        collect.assert_called_once()

    @unittest.skipUnless(shutil.which("node"), "Requires Node")
    def test_render_matches_one_unique_vote_only(self):
        test_ui_next.DashboardUpdates().evaluate(r"""
        const row={mint:'A',roster:'strength-pool-v1',at:now-1200,cycle:8};
        const result={...row,sample:{count:2,low:-16,high:5},marks:[
           {seconds:300,elapsed:307,state:'observed',change_pct:-12},
           {seconds:900,state:'missing'},{seconds:3600,state:'pending'}]};
        const rows=[result];
        const text=savedPricePath(row,{rows});
        for(const t of ['-12.00%','No reading','Waiting','-16.00%','+5.00%','exclude costs'])
           assert.ok(text.includes(t),t);
        assert.equal(savedPricePath({...row,cycle:9},{rows}),'');
        assert.equal(savedPricePath(row,{rows:[...rows,...rows]}),'');
        result.marks[0].change_pct='<test>';
        assert.equal(savedPricePath(row,{rows}),'');
        """)
