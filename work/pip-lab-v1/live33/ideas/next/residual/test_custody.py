"""Adversarial synthetic frames only. No time origin or external records."""
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import unittest

HERE = Path(__file__).resolve().parent
parse = run_path(str(HERE/"custody.py"))["parse"]
KEYS = tuple((f,s) for f in ("kucoin","binance") for s in "BNB BTC ETH SOL TAO XRP ZEC".split())


def frame(t):
    end = 3600*t+3600
    return tuple(dict(feed=f,symbol=s,hour=t,publication=end,receipt=end+1800,
                      revision=0,final=True,open=D(10+i),low=D(9+i),close=D(11+i))
                 for i,(f,s) in enumerate(KEYS))


def replace(rows, i, value):
    return rows[:i]+(value,)+rows[i+1:]


class Custody(unittest.TestCase):
    def test_frozen_contract(self):
        pins = {
            HERE.parent/"Protocol.md":"e6dcdb6b89008d7ab7db1f6a44290746a4b1055e2873cef6a25443335f86a8f5",
            HERE.parents[2]/"dataset/next/Prospective.json":"9024aba2e51bd267f7e68d351aa324946760ad0c9657eaba2b7a140741ef56af",
        }
        for p,pin in pins.items():
            self.assertEqual(sha256(p.read_bytes()).hexdigest(),pin)

    def test_both_hour_limits_and_exact_arrivals(self):
        expected = {k:(D(10+i),D(9+i),D(11+i)) for i,k in enumerate(KEYS)}
        for t in (-168,-1,0,8735):
            rows = frame(t)
            end = 3600*t+3600
            for p,r in ((end,end),(end,end+1800),(end+1800,end+1800)):
                v = tuple(dict(row,publication=p,receipt=r) for row in rows)
                good,errors = parse(t,v)
                self.assertFalse(errors)
                self.assertEqual(good,expected)
            for p,r in ((end-1,end),(end,end-1),(end+1,end),
                        (end,end+1801),(end+1801,end+1801)):
                self.bad(t,rows,4,dict(rows[4],publication=p,receipt=r))

    def bad(self,t,rows,i,item):
        good,errors = parse(t,replace(rows,i,item))
        self.assertTrue(errors)
        self.assertEqual(set(good),set(KEYS)-{KEYS[i]})
        self.assertEqual(good[KEYS[(i+7)%14]],tuple(rows[(i+7)%14][f] for f in ("open","low","close")))

    def test_missing_record_both_arms_and_entire_feed(self):
        rows = frame(-1)
        for i in range(14):
            good,errors = parse(-1,rows[:i]+rows[i+1:])
            self.assertTrue(errors)
            self.assertEqual(set(good),set(KEYS)-{KEYS[i]})
        for remaining in (rows[:7],rows[7:]):
            good,errors = parse(-1,remaining)
            self.assertTrue(errors)
            self.assertEqual(set(good),{(r["feed"],r["symbol"]) for r in remaining})

    def test_duplicates_never_pick_a_copy(self):
        v = frame(0)
        for extra in (dict(v[3]),dict(v[3],low=D(1)),dict(v[3],final=False),
                      dict(v[3],hour=-1),dict(v[3],extra=True)):
            for block in (v+(extra,), (extra,)+v, v+(extra,extra)):
                good,errors = parse(0,block)
                self.assertTrue(any("duplicate" in x for x in errors))
                self.assertEqual(set(good),set(KEYS)-{KEYS[3]})
        good,errors = parse(0,replace(v,8,v[3]))
        self.assertTrue(errors)
        self.assertEqual(set(good),set(KEYS)-{KEYS[3],KEYS[8]})

    def test_bad_frame_and_order(self):
        rows = frame(0)
        for label in (-169,8736,False,True,0.0,D(0),None,"0"):
            good,errors = parse(label,rows)
            self.assertTrue(errors)
            self.assertFalse(good)
        for invalid in (None,list(rows),iter(rows),{},()):
            good,errors = parse(0,invalid)
            self.assertTrue(errors)
            self.assertFalse(good)
        good,errors = parse(0,rows[7:]+rows[:7])
        self.assertTrue(any("order" in x for x in errors))
        self.assertEqual(set(good),set(KEYS))
        self.assertFalse(parse(0,frame(1))[0])

    def test_fields_identity_and_types(self):
        rows = frame(0)
        for item in (None,(),[],{},dict(rows[0],extra=True)):
            self.bad(0,rows,0,item)
        for field in rows[0]:
            self.bad(0,rows,0,{k:v for k,v in rows[0].items() if k!=field})
        for field, values in {
                "feed":["KuCoin","",None,[]], "symbol":["bnb","ADA",{},None],
                "hour":[False,D(0),0.0,1,-1], "publication":[3600.0,D(3600),True,"3600"],
                "receipt":[5400.0,D(5400),True,"5400"], "revision":[False,True,0.0,D(0),-1,1],
                "final":[False,1,"True",None]}.items():
            for v in values:
                self.bad(0,rows,0,dict(rows[0],**{field:v}))
        warm = frame(-1)
        self.bad(-1,warm,0,dict(warm[0],publication=False,receipt=True))

    def test_invalid_prices_and_low_equality(self):
        rows = frame(8735)
        for col in ("open","low","close"):
            for bad in (D(0),D("-0"),D(-1),D("NaN"),D("sNaN"),D("Infinity"),
                        D("-Infinity"),1,1.0,"1",None,True):
                self.bad(8735,rows,11,dict(rows[11],**{col:bad}))
        for bad in (dict(rows[0],low=D("10.0001")),dict(rows[0],close=D("8.99"))):
            self.bad(8735,rows,0,bad)
        for ok in (dict(rows[0],low=D(10)),dict(rows[0],close=D(9))):
            self.assertFalse(parse(8735,replace(rows,0,ok))[1])

    def test_returned_values_detached_and_repeatable(self):
        rows = frame(-168)
        copy = tuple(dict(r) for r in rows)
        good,errors = parse(-168,rows)
        self.assertEqual(rows,copy)
        rows[0]["open"] = D(200)
        self.assertEqual(good[KEYS[0]],(D(10),D(9),D(11)))
        self.assertEqual(parse(-168,copy),(good,errors))


if __name__=="__main__":
    unittest.main(verbosity=2)
