"""Offline checks for follow-up quote ordering and in-memory deadlines."""
import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from unittest.mock import patch

from core.spot_research import Cue, Research, Team
from dashboard.spot_watch import SpotWatch
from tests.test_spot_research import NOW, Source, group, row, spot


class FollowUps(unittest.TestCase):
    def test_locked_quote_excluded_at_both_boundaries(self):
        locked = spot("ADA", at=NOW + 920, bid=100, ask=100)
        with self.assertRaises(ValueError):
            Research().review([locked], NOW + 920)
        team = Team("networks")
        team.cues = [Cue("ADAUSDT", NOW, 100., 10, btc_ask=100.)]
        marks = team._track({"ADAUSDT": locked}, [], {}, NOW + 920)
        self.assertEqual((marks["pending"], marks["measured"]), (1, 0))
        active = spot("ADA", at=NOW + 935, bid=101, ask=102)
        ref = spot(at=NOW + 935, bid=100, ask=100)
        marks = team._track({"ADAUSDT": active}, [], {"BTCUSDT": ref}, NOW + 935)
        self.assertAlmostEqual(marks["mean"], 100 * (.998 * 101 / 100 - 1))
        self.assertIsNone(marks["recent"][0]["btc"])
        self.assertIsNone(marks["recent"][0]["edge"])

    def test_rejected_nonleading_quote_cannot_supply_a_bid(self):
        for changes in (dict(at=NOW + 918), dict(price=99.), dict(bid=99.8), dict(ask=101.)):
            with self.subTest(changes=changes):
                engine = Research()
                old = spot("ADA", "USDC", at=NOW + 920, volume=10)
                active = spot("ADA", at=NOW + 920)
                engine.review((old, active), NOW + 920)
                # A missing packet must not erase the ordering guard.
                engine.review((active,), NOW + 925)
                engine.teams["networks"].cues = [Cue("ADAUSDC", NOW, 100., 10)]
                doc = engine.review((replace(old, **changes), active), NOW + 930)
                self.assertEqual(row(doc, "ADA")["symbol"], "ADAUSDT")
                self.assertEqual(doc["omissions"], 1)
                self.assertEqual(group(doc, "networks")["marks"]["pending"], 1)
                valid = replace(old, at=NOW + 955, bid=100.5, ask=100.6)
                doc = engine.review((valid, active), NOW + 955)
                item = group(doc, "networks")["marks"]["recent"][0]
                self.assertEqual((item["state"], item["bid"], item["mark"]),
                                 ("measured", valid.bid, valid.at))

    def test_btc_ordering_checked_before_parallel_teams_use_a_secondary_pair(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            for changes in (dict(at=NOW + 918), dict(price=99.), dict(bid=99.8), dict(ask=101.)):
                with self.subTest(changes=changes):
                    engine = Research()
                    old = spot("BTC", "USDC", at=NOW + 920, volume=10)
                    primary = spot(at=NOW + 920)
                    engine.review((old, primary), NOW + 920, pool)
                    engine.teams["networks"].cues = [Cue("ADAUSDC", NOW, 100., 10, btc_ask=102.)]
                    current = spot("ADA", "USDC", at=NOW + 930, bid=101, ask=102)
                    doc = engine.review((replace(old, **changes), primary, current), NOW + 930, pool)
                    self.assertIn("MARKET_RISK", row(doc, "ADA")["vetoes"])
                    item = group(doc, "networks")["marks"]["recent"][0]
                    self.assertEqual(item["bid"], 101)
                    self.assertIsNone(item["btc"])
                    self.assertIsNone(item["edge"])
                    # A better synchronized comparison cannot be added retroactively.
                    doc = engine.review((replace(old, at=NOW + 941), current), NOW + 941, pool)
                    self.assertEqual(group(doc, "networks")["marks"]["recent"][0], item)

    def test_exact_deadline_and_benchmark_alignment_are_inclusive(self):
        engine = Research()
        engine.teams["networks"].cues = [Cue("ADAUSDT", NOW, 100., 10, btc_ask=105.)]
        current = spot("ADA", at=NOW + 1080, bid=101, ask=102)
        benchmark = spot(at=NOW + 1050, bid=103, ask=104)
        doc = engine.review((current, benchmark), NOW + 1080)
        item = group(doc, "networks")["marks"]["recent"][0]
        self.assertEqual(item["state"], "measured")
        self.assertAlmostEqual(item["btc"], 100 * (.998 * 103 / 105 - 1))
        self.assertAlmostEqual(item["edge"], item["change"] - item["btc"])


class CachedDeadlines(unittest.TestCase):
    def test_ages_pending_marks_without_refreshing_or_changing_measured_results(self):
        source = Source()
        now = NOW + 1070
        watch = SpotWatch(source=source, clock=lambda: now)
        watch.engine.teams["networks"].cues = [
            Cue("ADAUSDT", NOW - 1300, 100., 10, bid=101, read_at=NOW - 350),
            Cue("ADAUSDT", NOW, 100., 11, btc_ask=99.),
        ]
        watch.engine.teams["ai"].cues = [Cue("TAOUSDT", NOW + 20, 10., 12)]
        with patch.object(watch.engine.teams["gaming"], "review", side_effect=RuntimeError):
            watch.cycle()
        raw = watch.body()
        initial = group(json.loads(raw), "networks")["marks"]
        self.assertEqual((initial["pending"], initial["missed"]), (1, 0))
        now = NOW + 1080
        self.assertEqual(watch.body(), raw)
        now += .01
        result = json.loads(watch.body())
        self.assertEqual(result["expired"], 0)
        self.assertTrue(group(result, "gaming")["error"])
        self.assertEqual(group(result, "ai")["marks"]["pending"], 1)
        marks = group(result, "networks")["marks"]
        self.assertEqual((marks["pending"], marks["missed"]), (0, 1))
        self.assertEqual(marks["recent"][0], initial["recent"][0] | {"state": "missing"})
        self.assertEqual(marks["recent"][1], initial["recent"][1])
        for key in ("flags", "measured", "above", "mean"):
            self.assertEqual(marks[key], initial[key])
        now = NOW + 1101
        result = json.loads(watch.body())
        self.assertEqual(group(result, "ai")["marks"]["missed"], 1)
        self.assertEqual(group(result, "networks")["marks"], marks)
        self.assertEqual(watch._snapshot[0], raw)
        self.assertEqual(source.calls, 1)
        now = NOW + 1191
        self.assertEqual(json.loads(watch.body())["state"], "stale")
        self.assertEqual(source.calls, 1)
