"""Offline tests only. No window observation is read or published by these tests."""
from copy import deepcopy
from hashlib import sha256
from itertools import product
from pathlib import Path
from runpy import run_path
import unittest

F = run_path(str(Path(__file__).with_name("second.py")))
calculate, decode = F["calculate"], F["decode"]
START, END = F["START"], F["END"]


def fixture():
    # Three copies of a rejected old window exercise coverage in memory only.
    data = (F["ROOT"]/"steps/impact/Rows.json").read_bytes()
    if sha256(data).hexdigest() != "815a4b5e9fa0ed60862216cc965f99b38c9c84da858949e1c50ac8e323f8a4c1":
        raise ValueError("Changed prior diagnostic fixture")
    rows = decode(data)
    out = []
    for j in range(3):
        shift = 2460 + 600*j
        for r in rows:
            mig = r["migration_at"]
            out.append(dict(r,i=len(out),cycle=r["cycle"]+1000*j,at=r["at"]+shift,
                            migration_at=(mig+shift if mig is not None else None)))
    return out


def boundary():
    result = []
    for i, second in enumerate([90]+list(range(210,1711,100))):
        result.append(dict(fixture()[0],i=i,at=START+second,cycle=1+i,migration_at=START+second-90))
    return result


class Projection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = fixture()

    def test_coverage_and_nonmutation(self):
        before = deepcopy(self.rows)
        result = calculate(self.rows)
        self.assertEqual(before,self.rows)
        self.assertEqual(result["all"]["rows"], 3*56)
        self.assertEqual(result["all"]["markets_verified"], 3*50)
        self.assertEqual(result["guard"]["rows"],3*17)
        self.assertEqual(result["guard50"]["rows"],3*7)
        self.assertEqual(result["guard50"],result["sizes"]["500000"])
        self.assertEqual(result["guard"]["repeats"],3*17-4)
        self.assertEqual(result["guard"]["pools"],3)
        self.assertEqual(result["guard"]["approved"],0)
        self.assertEqual(result["first"],None)
        self.assertFalse(result["first_50"] or result["first_usable"])
        self.assertEqual(result["comparisons"],[])
        self.assertEqual(result["guard"]["blocked_by_fee"],0)

    def test_inclusive_boundaries_and_integer_time(self):
        rows = boundary()
        result = calculate(rows)
        self.assertEqual(result["coverage"],dict(ok=True,start_gap_s=90,end_gap_s=90,max_gap_s=120))
        self.assertEqual(result["guard"]["rows"],len(rows))
        for i,value in ((0,START+90.001), (0,START-1), (1,START+210.001), (-1,END), (-1,END-90.001)):
            example = deepcopy(rows)
            example[i]["at"] = value
            with self.assertRaises(ValueError):
                calculate(example)

    def test_freshness_and_source_flags(self):
        rows = boundary()
        for key,value in [(k,False) for k in F["_MARKET"]+["rug","migration"]]+[
                ("migration_at",None),("migration_at",START-0.001),("migration_at",START+91)]:
            example = deepcopy(rows)
            example[0][key] = value
            self.assertEqual(calculate(example)["guard"]["rows"], len(rows)-1)

    def test_invalid_shape_or_vote(self):
        for key,value in (("rug",1),("veto",False),("source",1),("macro_reason","approved"),
                          ("macro",True),("quote_reason","new"),("inferred","new"),("amount",0),
                          ("back",1),("cycle",0),("i",False),("new_field",None),("asset",5),
                          ("at",float("nan")),("pool",1),("migration_at",True),("threshold",1),
                          ("principal",True),("ceiling",0),("impact_kind","none")):
            rows = deepcopy(self.rows)
            rows[0][key] = value
            with self.subTest(key=key),self.assertRaises(ValueError):
                calculate(rows)

    def test_missing_and_reordered(self):
        for value in ([], {}, None, self.rows[:30], self.rows[::-1], self.rows[1:]):
            with self.assertRaises(ValueError):
                calculate(value)
        for key,value in (("cycle",1),("at",START+89),("pool",3),("asset",2)):
            rows = boundary()
            rows[1][key] = value
            if key == "pool":
                rows[2].update(asset=3,pool=4)
            with self.subTest(key=key),self.assertRaises(ValueError):
                calculate(rows)

    def test_decode_rejects_nonstandard_json(self):
        for value in (b'{"x":1,"x":2}',b'[NaN]',b'[Infinity]',b'[-Infinity]',b'\xff'):
            with self.assertRaises(ValueError):
                decode(value)

    def test_integer_fee_only(self):
        # Isolated arithmetic, no market or vote is approved by this exercise.
        for p,fee in product((1,499999,500000,500001,750000,820000,999999,1000000),(0,1,20000)):
            bound = (19*p+19)//20
            for back in {max(1,bound-1),bound,bound+2*fee,max(1,bound+2*fee-1)}:
                r = dict(self.rows[0],principal=p,fee=fee,threshold=bound+2*fee,
                         amount=p,quote=True,quote_reason="verified",back=back,
                         ceiling=(20*back-19*p)//40,side="unknown",impact_kind="none",
                         band="unknown",route_also=False,exit_skipped=False)
                t = F["_terms"](r)
                self.assertEqual(t["pass_charged"],20*(back-2*fee)>=19*p)
                self.assertEqual(t["pass_zero"],20*back>=19*p)
                for key in ("back","amount","ceiling"):
                    with self.assertRaises(ValueError):
                        F["_terms"](dict(r,**{key:None}))

    def test_failed_charged_different_from_changed(self):
        # Arithmetic only. A veto remains in every record, including priced cases.
        row = self.rows[0]
        actual = [(row,False,False,False,dict(pass_charged=a,pass_zero=b))
                  for a,b in ((False,False),(False,True),(True,True))]
        result = F["_group"](actual+[(row,False,False,False,None)])
        self.assertEqual([result[k] for k in ("rows","usable","blocked_by_fee","passed_with_fee",
                                            "passed_zero_fee","changed","approved")],[4,3,2,1,2,1,0])


if __name__ == "__main__":
    unittest.main()
