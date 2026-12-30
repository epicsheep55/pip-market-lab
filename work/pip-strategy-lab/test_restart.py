"""Isolate the research continuation and its coverage display. No connection to the wallet."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch,AsyncMock
import json
from test_observation import sample,desk,state,journal
import resume_observation as resume
import restart_note
import route_reasons
from records import ROOT

class ResumeBoundary(unittest.IsolatedAsyncioTestCase):
    def test_interrupted_files_remain_byte_exact(self):
        for name in resume.PINS:
            data=(resume.COPY/(name+".jsonl")).read_bytes()
            self.assertTrue(resume.valid(name,data))
            self.assertFalse(resume.valid(name,data[:-1]))
            self.assertFalse(resume.valid(name,data[:-2]+b"!\n"))
            self.assertFalse(resume.valid(name,data+b"\n"))
    def test_interval_counts(self):
        g=restart_note.gap_report(resume.START+5)
        self.assertIsNone(g)
        g=restart_note.gap_report(resume.END)
        self.assertEqual((g["previous"],g["first"],g["skipped_cycles"]),(2819,2837,17))
        self.assertEqual((g["verified"],g["approvals"],g["warnings"]),(13,0,1))
        self.assertLess(g["before"],g["resumed"])
        self.assertLessEqual(g["resumed"],g["after"])
        self.assertEqual(len(g["stopped"]),4)
    def test_bad_comparison_cannot_be_released(self):
        data=dict(generated=resume.END,collection={},prospective={"coverage":{"comparable":True}})
        with self.assertRaises(ValueError):restart_note.mark(data)

    async def test_gap_warning_blocks_price(self):
        r,_,_=sample()
        v=dict(r,at=resume.START+3600,cycle=4000)
        d=desk(v)
        s=state(v)
        with patch.object(d,"visit",new=AsyncMock(side_effect=AssertionError("exclusion failed"))):
            await resume.observe(d,s,[v],{v["mint"]})
        notes=journal(d)
        self.assertEqual([x["kind"]for x in notes],["cycle","skip"])
        self.assertEqual(notes[1]["status"],"issuer warning in gap")
        self.assertEqual(notes[0]["rows"],[v])
        self.assertNotIn("judgment",d.count)
        self.assertEqual(d.samples.n,0)

    async def test_unflagged_uses_original_decision(self):
        r,_,_=sample()
        v=dict(r,at=resume.START+3600,cycle=4000)
        d=desk(v)
        s=state(v)
        with patch.object(d,"visit",new=AsyncMock())as visit:
            await resume.observe(d,s,[v],{"other"})
            visit.assert_awaited_once_with(s,[v])

class RouteDisplay(unittest.TestCase):
    def test_missing_is_not_a_failed_quote(self):
        self.assertNotEqual(route_reasons.NAMES["unmatched"],route_reasons.NAMES["unsupported_route"])
        self.assertNotEqual(route_reasons.NAMES["deferred"],route_reasons.NAMES["covered_over_cap"])
    def test_one_rejection_per_review(self):
        r,_,_=sample()
        a={(r["cycle"],r["mint"]):r}
        x=route_reasons.section(a,dict.fromkeys(a,"deferred"))
        self.assertEqual((x["total"],x["counts"],x["accepted"]),(1,{"deferred":1},0))
        self.assertEqual(route_reasons.section({},{})["highest"],0)
    def test_cache_rejects_tampering(self):
        with TemporaryDirectory(dir=ROOT)as tmp,patch.object(route_reasons,"HERE",Path(tmp)):
            (Path(tmp)/"fake.json").write_text("{}","utf8")
            with self.assertRaises(ValueError):route_reasons.assign({})
    def test_digest_covers_vote_and_price(self):
        r,_,_=sample()
        seq=route_reasons.key(r)
        self.assertEqual(seq,route_reasons.key(dict(reversed(tuple(r.items())))))
        self.assertNotEqual(seq,route_reasons.key(dict(r,price=r['price']*2)))
        self.assertNotEqual(seq,route_reasons.key(dict(r,yes=[])))
