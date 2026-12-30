"""Only invented receipts. No file access to any market observations."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import unittest
from decimal import Decimal as D, localcontext
from fractions import Fraction as F
import random
import rules as check

def record(i, **replace):
    return dict(dict(id=str(i), symbol="A"+str(i), slug="a-"+str(i), active=True, price="10",
                     page=min((i-1)//100, 19), d="1", w="1", h="1", cap="100000000",
                     volume="10000000", rank=i), **replace)

def visit(*rows, status="complete"):
    return {"status":status, "rows":list(rows), "screen":{"picks":dict.fromkeys(check.BOOKS,["99"])}}

def compare(left, right, name="broad"):
    return check.compare(left, right)[name]

def labels(*rows):
    return check.screen(rows)["counts"]

class Market(unittest.TestCase):
    def test_coverage(self):
        sample = [record(i, w=str(i%51+1), h="0.2", d="5") for i in range(1,2001)]
        for n in [1,37,100,500,1000,2000]:
            here = sample[:n]
            groups = check.screen(here)
            self.assertEqual([groups[k] for k in ("raw","distinct","duplicates","collisions","conflicts")],
                             [n,n,0,0,0])
            self.assertEqual(groups["counts"], {"eligible":n})
            self.assertEqual(groups["picks"]["liquid"], [str(i) for i in range(1,min(n,5)+1)])
            self.assertEqual(groups,check.screen(list(reversed(here))))
            self.assertEqual(check.screen(here,False)["picks"],{k:[] for k in check.BOOKS})
    def test_order_and_cutoff(self):
        rr = [record(i) for i in (100,101,102,20,9,10,55,77)]
        rr += [record(103, volume="50000000",w="10"),record(99, volume="15000000",w="22")]
        self.assertEqual(check.screen(rr)["picks"],{
            "liquid":["99","9","10","20","55"],"core":["99","9","10","20","55"],
            "broad":["103","99","9","10","20"]})
    def test_lower_of_three_changes(self):
        rs = [record(4,h="0.01",w="50",d="10"), record(3,h="5",w="3",d="10"),
              record(2,h="0.15",w="60",d="0.25"), record(1,h="1",d="15",w="31")]
        self.assertEqual(check.screen(rs)["picks"]["broad"],["1","3","2","4"])
    def test_filter_bounds(self):
        cases = dict(h=[("0","movement"),("0.00001","eligible"),("5","eligible"),("5.00001","movement")],
                     d=[("0.249999","movement"),("0.25","eligible"),("15","eligible"),("15.1","movement")],
                     w=[("0","movement"),("60","eligible"),("60.01","movement")],
                     cap=[("99999999.9999999999999999999999999","depth"),("100000000","eligible")],
                     volume=[("9999999.9999999999999999","depth"),("10000000","eligible")],
                     price=[("0","price"),("-1","price"),("0."+"0"*79+"1","eligible"),("1"+"0"*80,"eligible")])
        for key, pairs in cases.items():
            for x, expected in pairs:
                self.assertEqual(labels(record(1, **{key:x})), {expected:1})
        for key in check.NUMERIC:
            self.assertEqual(labels(record(1, **{key:None})), {("price" if key=="price" else "missing"):1})
        for key in check.RANGES.keys() | {"rank"}:
            self.assertEqual(labels(record(1, **{key:None})), {"identity":1})
    def test_global_conflicts(self):
        rr = [record(1),record(1,page=1),record(2, symbol="A1"),record(3, rank=2),
              record(4, active=False, rank=3),record(5, rank=3,price=None),record(6,id=None,symbol="A1")]
        self.assertEqual(check.screen(rr),
            {"raw":7,"distinct":5,"duplicates":2,"collisions":4,"conflicts":6,
             "counts":{"identity":1,"inactive":1,"duplicate":2,"collision":1,"rank":2},
             "picks":{k:[] for k in check.BOOKS}})
    def test_incomplete_data_and_inactive(self):
        rr = [record(1,active=False,price=None),record(2,cap="1",h=None),record(3,d="-1",volume=None),
              record(4,price="0",h=None),record(5,volume="0",d="0"),record(6,slug=None,active=False)]
        self.assertEqual(labels(*rr),{"inactive":1,"missing":2,"price":1,"depth":1,"identity":1})
    def test_format_rejections(self):
        bad = {"id":[True,0,"1.01","0","01","1"*19,"Ⅵ","１"], "symbol":["a","….","a-B","_ABC","A"*33],
               "rank":[0,False,1.5,"1",10**8+1], "active":[None,0,1,"true"], "page":[-1,False,20],
               "slug":["HH","a b","--","w"*97],
               "h":[True,0,1.2,{},[],"","-0","NaN","Infinity"," 2","1.5 ","0.0","7.70","01",
                    "1e5","0."+"0"*80+"1","9"*49,"1"+"0"*81,"۱"]}
        for key, vals in bad.items():
            for x in vals:
                with self.subTest(field=key, bad=x), self.assertRaises(ValueError):
                    check.screen([record(1, **{key:x})])
        for x in (None,[],{},record(2,unwanted=True)):
            with self.assertRaises(ValueError):
                check.screen([x])

class Pair(unittest.TestCase):
    def test_no_use_of_published_picks(self):
        a = visit(record(1))
        z = visit(record(1,h=None,volume=None,cap="0",d="-1"))
        outcome = compare(a,z)
        self.assertEqual(outcome["state"],"observed")
        self.assertEqual(outcome["legs"][0]["id"],"1")
        self.assertEqual(outcome["gross"],"0.000000")
        self.assertEqual(outcome["net20"],"-2.475050")
        self.assertEqual(outcome["net50"],"-6.169154")
    def test_unknown_empty_and_idle(self):
        for z in (None,visit(status="unknown"),visit(status="halted")):
            result = compare(visit(record(1)),z)
            self.assertEqual((result["state"],result["slots"],result["priced"]),("unknown",1,0))
            self.assertEqual(result["legs"][0]["status"],"unknown")
            for k in check.MONEY:
                self.assertIsNone(result[k])
                self.assertIsNone(result["legs"][0][k])
            skipped = compare(z,visit(record(1)))
            self.assertEqual((skipped["state"],skipped["legs"],skipped["slots"]),("unknown",[],0))
        idle = compare(visit(record(8,price=None)),visit(record(8)))
        self.assertEqual((idle["state"],idle["slots"],idle["legs"]),("idle",0,[]))
        self.assertEqual([idle[k] for k in check.MONEY],["0.000000"]*3)
    def test_no_bridge_or_hindsight(self):
        visits = [visit(record(1)),None,visit(record(1,price="9999")),visit(record(1,price="10000"))]
        self.assertEqual([compare(l,r)["state"] for l,r in zip(visits,visits[1:])],
                         ["unknown","unknown","observed"])
        self.assertEqual(compare(visits[0],visits[2])["state"],"observed") # hence bind adjacency
        first = visit(*(record(i) for i in range(1,7)))
        for final in (visit(record(6,price="9000")),visit(record(1,price="11")),None):
            self.assertEqual([x['id'] for x in compare(first,final)['legs']],["1","2","3","4","5"])
    def test_incomplete_collision_and_changed(self):
        first = visit(*(record(i) for i in range(1,6)))
        last = visit(record(1,price="11",rank=1001),record(2,slug="new"),record(3,symbol="NEW"),
                     record(4,symbol="A5"),record(5))
        res = compare(first,last)
        self.assertEqual(res["state"],"incomplete")
        self.assertEqual(res["priced"],1)
        self.assertEqual([x['status'] for x in res["legs"]],
                         ["matched","changed","changed","missing","missing"])
        self.assertEqual(res["legs"][0]["gross"],"62.000000")
        for key in check.MONEY:
            self.assertIsNone(res[key])
        for invalid in (visit(record(1),record(1)),visit(record(1,active=False)),
                        visit(record(1),record(2,rank=1)),visit(record(1,rank=None)),visit(record(1,price=None))):
            self.assertEqual(compare(visit(record(1)),invalid)["legs"][0]["status"],"missing")
    def test_round_once(self):
        first = visit(*(record(i,price="1240000000") for i in range(1,6)))
        final = visit(*(record(i,price="1240000001") for i in range(1,6)))
        res = compare(first,final)
        self.assertEqual([x["gross"] for x in res["legs"]],["0.000000"]*5)
        self.assertEqual(res["gross"],"0.000002")
        self.assertEqual(compare(final,first)["gross"],"-0.000002")
        self.assertEqual(check.report(F(-1,2000000)),"0.000000")
        self.assertEqual(check.report(F(-3,2000000)),"-0.000002")
    def test_offline_return_grid(self):
        rng = random.Random(236)
        with localcontext() as ctx:
            ctx.prec = 75
            for _ in range(125):
                n = rng.randrange(1,6)
                p = [str(rng.randrange(1,10**9)) for _ in range(n)]
                q = [str(rng.randrange(1,10**9)) for _ in range(n)]
                before, after = [visit(*(record(i+1,price=price) for i,price in enumerate(arr)))
                                 for arr in (p,q)]
                got = compare(before, after)
                for key, b in zip(check.MONEY,(0,20,50)):
                    target = sum(D(620)*(D(last)*(10000-b)/(D(first)*(10000+b))-1)
                                 for first,last in zip(p,q,strict=True))
                    self.assertEqual(got[key],format(target,".6f"))

if __name__ == "__main__":
    unittest.main()
