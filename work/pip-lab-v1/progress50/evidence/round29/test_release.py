"""Lead verification of the two sealed documents and the public score."""
from copy import deepcopy
from hashlib import sha256
import unittest

import discovery as d
from examples import sample, review, pack

SEAL = ("a8ce00e449c3c6a264a870eb2af2d8a4a785f72870c8a08c970c322995aee327",
        "1a8653e6eea63155ff1062358468cb476366bc856b7b0aec33291ddb733ec71a",
        201000)


class Release(unittest.TestCase):
    def setUp(self):
        self.previous = d.status()
        self.assertEqual((self.previous["gone"],self.previous["n"]),(1,4))
        self.assertIsNone(self.previous["accepted_index"])

    def tearDown(self):
        self.assertEqual(d.status(),self.previous)

    def test_fixed_positive(self):
        q = sample()
        self.assertEqual(pack(q),(d.HERE/"SyntheticSnapshot.json").read_bytes())
        self.assertEqual(pack(review(q,201000)),(d.HERE/"SyntheticReview.json").read_bytes())
        out = d._sealed("synthetic", SEAL)
        self.assertTrue(out["synthetic"])
        self.assertEqual(out["accepted_index"],0)
        self.assertEqual(out["matching"],[0,1])
        self.assertNotIn("gone",out)
        self.assertFalse(any(out[k] for k in ("price_pair","costs_verified","verified_trades","live_authority")))

    def test_bad_release(self):
        a,b,t = SEAL
        for sealed in ((b,a,t),(a,b,t+1),(a,b,t-1),(a,a,t),(a,"0"*64,t),
                       ("0"*64,b,t),None,[a,b,t],(a,b)):
            with self.subTest(seal=sealed), self.assertRaises(ValueError):
                d._sealed("synthetic",sealed)

    def test_historical_dates_fail_even_if_relabelled(self):
        q = sample()
        q["kind"] = "retained"
        r = dict(review(q,201000),kind="retained")
        with self.assertRaisesRegex(ValueError,"Historical input"):
            d._check(pack(q),pack(r),201000,"retained")
        with self.assertRaises(ValueError):
            d.exercise(pack(q),pack(r),201000)

    def test_old_sample_cannot_advance(self):
        raw = (d.BASE/"steps/sample/Rows.json").read_bytes()
        proof = (d.BASE/"execution/round24/Result.json").read_bytes()
        with self.assertRaises(ValueError):
            d.exercise(raw,proof,201000)

    def test_immutable_input_clock(self):
        q = sample()
        record = pack(review(q,201000))
        for stamp in (199999,200000,201001,True,201000.0):
            with self.assertRaises(ValueError):
                d.exercise(pack(q),record,stamp)
        with self.assertRaises(ValueError):
            d.exercise(pack(q)+b" ",record,201000)

    def test_thresholds_and_expired_first(self):
        for field in ("market_ms","migration_ms"):
            for age in (89999,90000,90001):
                q = sample()
                q["rows"][0][field] = 201000-age
                result = d.exercise(pack(q),pack(review(q,201000,expired=age>90000)),201000)
                self.assertEqual(result["first"],0)
                self.assertEqual(result["accepted_index"],None if age>90000 else 0)
                self.assertEqual(result["matched"],age<=90000)
                if age>90000:
                    with self.assertRaises(ValueError):
                        d.exercise(pack(q),pack(review(q,201000,[1])),201000)

    def test_scan_rejections_allow_next_eligible(self):
        for flag in ("covered","confirmed","source","same_pool","same_mint","dex",
                     "market_ms","migration_ms","veto","RUG_GUARD","MACRO_CHIEF","MIGRATION"):
            q = sample()
            first = q["rows"][0]
            if flag.isupper():
                next(v for v in first["votes"] if v["agent"]==flag)["vote"] = "NO"
            else:
                first[flag] = dict(dex="elsewhere", market_ms=None,migration_ms=None,veto=True).get(flag,False)
            result = d.exercise(pack(q),pack(review(q,201000,[1])),201000)
            self.assertEqual(result["accepted_index"],1)
            self.assertEqual(result["rejected"],1)
            self.assertTrue(result["synthetic"])

    def test_no_hiding_malformed_later_observation(self):
        q = sample()
        for key in q["rows"][1]:
            altered = deepcopy(q)
            del altered["rows"][1][key]
            r = review(q,201000)
            r["snapshot_sha256"] = sha256(pack(altered)).hexdigest()
            with self.assertRaises(ValueError):
                d.exercise(pack(altered),pack(r),201000)

    def test_no_public_state_change(self):
        modified = d.status()
        modified["gone"] = 4
        modified["live_authority"] = True
        modified["verified_trades"] = 100
        for input_ in (modified, None, SEAL):
            with self.assertRaises(TypeError):
                d.status(input_)
