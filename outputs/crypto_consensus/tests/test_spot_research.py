"""Offline checks for category routing, independence and delayed reference marks."""
from __future__ import annotations

import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path
from unittest.mock import patch

from core.spot_research import DAY, Cue, Research, Team, _checked
from dashboard.spot_watch import ObservationLog, SpotWatch
from data.spot_public import PublicError, Spot
from tests.test_spot_panel import NOW, panel, snapshot


def spot(k="BTC", q="USDT", at=NOW, **attrs):
    return Spot(**vars(snapshot(k, q, at=at, **attrs)))


def group(doc, name="majors"):
    return next(t for t in doc["teams"] if t["key"] == name)


def row(doc, name="BTC"):
    return next(s for t in doc["teams"] for s in t["rows"] if s["base"] == name)


def rising(t, base="BTC", q="USDT", **overrides):
    val = 100 + .0004 * (t - NOW)
    return spot(base, q, t, **(dict(price=val, bid=val-.01, ask=val+.01) | overrides))


def full(q, series=15):
    for i in range(series):
        t = NOW + 65*i
        doc = q.review((rising(t), rising(t, "ETH")), t)
    return doc


class Source:
    retry_at = 0
    stale_count = 0

    def __init__(self):
        self.calls = 0
        self.age = 0
        self.error = None

    def read(self, now):
        self.calls += 1
        if self.error:
            raise self.error
        return (rising(now - self.age), rising(now, "ETH"), rising(now, "ETH", "USDC", volume=7000))


class Scanners(unittest.TestCase):
    def test_deduplicate_and_choose_volume(self):
        items = (spot(), spot("BTC", "USDC", volume=1e9), spot("ETH"), spot("USDC"), spot("XYZA"), spot("DOGE"))
        d = Research().review(items, NOW)
        self.assertEqual((len(d["teams"]), d["pairs"], d["coins"], d["panels"]), (11,6,5,36))
        self.assertEqual(row(d)["quote"], "USDC")
        self.assertEqual(row(d,"DOGE")["team"],"memes")
        for k in ("USDC","XYZA"):
            r = row(d,k)
            self.assertEqual((r["votes"], r["passed"], r["waiting"]), ([],False,0))
        self.assertTrue(d["research"])
        self.assertFalse(d["trading"])
        self.assertNotIn("approved",json.dumps(d))
        self.assertEqual(d["flagged"],0)

    def test_reject_bad_inputs_and_identical_symbols(self):
        for bad in (spot(at=NOW-121), spot(price=float("nan")), spot(minimum=-5),
                    spot(at=NOW+1),spot(symbol="BTCUSDC"),spot("X/1"),spot(ask=1)):
            with self.assertRaises(ValueError):
                Research().review([bad], NOW)
        with self.assertRaises(ValueError):
            Research().review([spot(),spot()], NOW)
        q=Research()
        q.review([spot()], NOW)
        with self.assertRaises(ValueError):
            q.review([spot()], NOW)

    def test_own_currency_veto_even_when_other_btc_pair_has_higher_volume(self):
        items=(spot(),spot("BTC","USDC",pct24=-10,volume=1e5),spot("ETH","USDC"))
        d=Research().review(items,NOW)
        self.assertIn("MARKET_RISK",row(d,"ETH")["vetoes"])
        self.assertIn("BTCUSDC",row(d,"ETH")["votes"][0]["reason"])
        self.assertFalse(row(d)["vetoes"])
        d=Research().review([items[0],items[2]],NOW)
        self.assertIn("MARKET_RISK",row(d,"ETH")["vetoes"])
        self.assertFalse(row(d,"ETH")["passed"])

    def test_stable_properties_and_parallel_agreement(self):
        spots=(spot(),spot("ETH"),spot("SOL"),spot("JUP"),spot("TAO"),spot("ADA"),spot("OP"),
               spot("LINK"),spot("GALA"),spot("LTC"),spot("DOGE"),spot("XYYZZ"),spot("USDC"))
        with ThreadPoolExecutor(max_workers=4) as pool:
            a=Research().review(spots,NOW,pool)
        b=Research().review(spots,NOW)
        self.assertEqual(a,b)
        self.assertTrue(all(x["rounds"]==1 and x["count"] for x in a["teams"]))
        self.assertEqual(a["panels"],132)

    def test_tally_rechecked_without_trusting_partial_or_vetoed_passes(self):
        v=panel()
        self.assertTrue(_checked(v))
        self.assertFalse(_checked(dict(v,vetoes=["MARKET_RISK"])))
        for change in (dict(votes=v["votes"][:-1]),dict(yes=9),dict(waiting=1),
                       dict(votes=v["votes"][:-1]+[v["votes"][0]])):
            with self.assertRaises(ValueError):
                _checked(v|change)
        v=panel(btc=spot("BTC",pct24=-22))
        self.assertFalse(_checked(dict(v,passed=True,vetoes=[])))

    def test_ten_votes_without_two_windows_does_not_pass(self):
        d=Research().review([spot()],NOW)
        self.assertEqual((row(d)["yes"],row(d)["waiting"],d["flagged"]),(10,2,0))
        self.assertEqual(group(d)["warm"],1)
        d=full(Research())
        self.assertEqual((row(d)["yes"],row(d)["waiting"],d["flagged"]),(12,0,2))
        self.assertEqual(group(d)["marks"]["flags"],1)

    def test_no_backdated_marks_and_no_mixing_quotes(self):
        engine=Research()
        full(engine)
        t=NOW+14*65
        first=engine.teams["majors"].cues[0]
        self.assertEqual(first.at,t)
        self.assertEqual(first.symbol,"BTCUSDT")
        for dt in (250,890,900,930):
            d=engine.review((rising(t+dt,"BTC","USDC"),),t+dt)
        self.assertEqual(group(d)["marks"]["measured"],0)
        d=engine.review((rising(t+980),),t+980)
        score=group(d)["marks"]
        self.assertEqual(score["measured"],1)
        self.assertAlmostEqual(score["recent"][0]["edge"],0.)
        self.assertAlmostEqual(score["recent"][0]["change"],100*(.998*rising(t+980).bid/first.ask-1))

    def test_missing_exit_stays_missing_unaligned_comparison_missing(self):
        t=Team("networks")
        t.cues=[Cue("ADAUSDT",NOW,100.,10,btc_ask=100.)]
        q={"ADAUSDT":spot("ADA",at=NOW+1000,bid=101,ask=102)}
        out=t._track(q,[],{"BTCUSDT":spot(at=NOW+940)},NOW+1000)
        self.assertEqual(out["measured"],1)
        self.assertIsNone(out["recent"][0]["edge"])
        t.cues=[Cue("ADAUSDT",NOW,100.,10)]
        z=t._track(q,[],{},NOW+1081)
        self.assertEqual(z["missed"],1)
        self.assertIsNone(z["mean"])
        self.assertEqual(t._track(q,[],{},NOW+DAY+1)["flags"],0)

    def test_gap_and_pair_switch_cannot_inherit_an_approval(self):
        r=Research()
        full(r)
        t=NOW+15*65
        switch=r.review((rising(t,"BTC","USDC"),),t)
        self.assertEqual(row(switch)["waiting"],2)
        self.assertEqual(switch["flagged"],0)
        d=r.review((rising(t+1000),),t+1000)
        self.assertEqual(d["flagged"],0)
        self.assertIsNone(row(d)["pct5"])

    def test_one_team_failure_not_promoted_or_shared(self):
        r=Research()
        with patch.object(r.teams["majors"],"review",side_effect=RuntimeError("private field")):
            d=r.review([spot(),spot("JUP")],NOW)
        self.assertEqual((d["coins"],d["faults"],d["flagged"]),(1,1,0))
        self.assertTrue(group(d)["error"])
        self.assertNotIn("private field",json.dumps(d))
        self.assertEqual(group(d,"defi")["count"],1)


class Persistence(unittest.TestCase):
    def setUp(self):
        self.directory=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()/"study"
        self.old=ObservationLog(self.directory)
        self.q=Research()
        full(self.q)

    def test_history_only_restoration(self):
        self.assertTrue(self.old.persist(self.q))
        new=Research()
        log=ObservationLog(self.directory)
        log.load(new,NOW+1000)
        self.assertTrue(log.usable)
        self.assertEqual(self.q.teams["majors"].cues,new.teams["majors"].cues)
        self.assertFalse(new.teams["majors"].history)
        self.assertIsNone(new.last)
        self.assertEqual(new.sequence,0)
        self.assertEqual(set(json.loads(self.old.dest.read_bytes())),{"schema","teams"})

    def test_deleted_or_external_writes_never_overwritten(self):
        self.old.persist(self.q)
        self.old.dest.unlink()
        self.assertFalse(self.old.persist(self.q))
        self.assertFalse(self.old.dest.exists())
        self.old.dest.write_bytes(b"unrelated")
        new=ObservationLog(self.directory)
        new.load(self.q,NOW+950)
        self.assertFalse(new.usable)
        self.assertFalse(new.persist(self.q))
        self.assertEqual(self.old.dest.read_bytes(),b"unrelated")

    def test_unknown_schema_or_corrupt_entry(self):
        self.directory.mkdir()
        value=asdict(Cue("BTCUSDT",NOW,100.,11))
        for bad in (dict(at=NOW+2),dict(ask=0),dict(yes=9),dict(symbol="JUPUSDT"),
                    dict(bid=98,read_at=NOW+2),dict(btc_bid=20),dict(bid="99")):
            self.old.dest.write_text(json.dumps(dict(schema=1,teams={"majors":[value|bad]})),"utf8")
            log=ObservationLog(self.directory)
            r=Research()
            log.load(r,NOW)
            self.assertFalse(log.usable)
            self.assertEqual(r.teams["majors"].cues,[])


class Watch(unittest.TestCase):
    def setUp(self):
        self.at=NOW
        self.source=Source()
        self.watch=SpotWatch(source=self.source,clock=lambda:self.at)

    def view(self):return json.loads(self.watch.body())

    def test_readers_never_initiate_network_calls(self):
        self.assertEqual(self.view()["state"],"starting")
        self.watch.cycle()
        for _ in range(10):
            self.watch.cycle()
            self.assertEqual(self.view()["state"],"ready")
        self.assertEqual(self.source.calls,1)
        self.at+=121
        self.assertFalse(self.view()["teams"])
        self.watch.close()
        self.watch.cycle()
        self.assertEqual(self.source.calls,1)

    def test_oldest_btc_expires_before_its_document(self):
        self.source.age=109
        for i in range(15):
            self.at=NOW+65*i
            self.watch.cycle()
        self.assertGreater(self.view()["flagged"],0)
        self.at+=12
        d=self.view()
        self.assertEqual(d["state"],"ready")
        self.assertEqual(d["flagged"],0)
        self.assertIsNone(group(d)["lead"])
        self.assertFalse(row(d,"ETH")["passed"])

    def test_cooldown_and_sanitized_failures(self):
        self.source.error=PublicError("Public spot feed returned HTTP 429",NOW+1800)
        self.watch.cycle()
        view=self.view()
        self.assertEqual(view["http"],429)
        self.assertEqual(view["retry"],NOW+1800)
        self.at+=500
        self.watch.cycle()
        self.assertEqual(self.source.calls,1)
        self.at+=1400
        self.source.error=Exception("secret-test")
        self.watch.cycle()
        self.assertEqual(self.view()["state"],"retrying")
        self.assertNotIn("secret-test",str(self.view()))
