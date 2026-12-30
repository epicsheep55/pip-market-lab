"""Deterministic fabricated signals and conservation checks. Never part of measured profits."""
import unittest
from copy import deepcopy
from shared_book import *
from test_portfolio import invented

def build(amount=.42,sol=61.60):
    rows,archive,path=invented(offset=7200,amount=amount,sale=round(amount*1.3e6),sol=sol)
    obs=audit(rows)
    tape=later_candidates(obs,END,15)
    return obs,tape,archive

def evaluate(obs,tape,page,mode="shared",at=END):
    return simulate("wallet",tape,page,PRIMARY,mode,15,cut=at,stream=obs)

class Checks(unittest.TestCase):
    def test_setup(self):
        o,t,a=build()
        row=t[0]["row"]
        book=initial(DOLLAR,[],61.60)
        with self.assertRaisesRegex(ValueError,"stop margin"):allocate(book,row,False,row["at"])
        b,p,s,cap=allocate(book,row,True,row["at"])
        self.assertLessEqual(p.basis_usd+s,cap)
        self.assertTrue(b.has_wsol)
        self.assertFalse(book.has_wsol)
        self.assertEqual(s,D(754475+50_000)*D("61.60")/10**9)
        self.assertEqual(b.tied_lamports,754475)
        self.assertEqual(b.fees_lamports,50000)
        c,p2,s2,_=allocate(b,row,True,row["at"])
        self.assertEqual(s2,0)
        self.assertEqual(c,b)
        self.assertEqual(p,p2)
    def test_fee_and_account_total(self):
        x=evaluate(*build())
        self.assertEqual((x['entered'],x['closed']),(1,1))
        self.assertAlmostEqual(x["net"],.126-x['deposits']-x['fees'])
        self.assertAlmostEqual(x['fees'],3*.00308)
        self.assertLess(x['stress'],x["net"])
        self.assertFalse(x["lead"])
        z=x["release"]
        self.assertEqual(z["accounts"],2)
        self.assertAlmostEqual(z["allowance"],.00616)
        self.assertAlmostEqual(z["flat_cash"],x["net"]+x["deposits"]-.00616)
        self.assertAlmostEqual(z["flat_stress"],x["stress"]+x["deposits"]-.00616)
    def test_no_new_spending_if_declined(self):
        data=build()
        x=evaluate(*data,"original")
        self.assertEqual((x["setup"],x["fees"],x["deposits"]),(0,0,0))
        self.assertEqual((x["entered"],x["blocked"]["stop margin"]),(0,1))
        self.assertIsNone(x["net"])
    def test_new_input_needs_new_quote(self):
        x=evaluate(*build(.82))
        self.assertEqual(x['blocked'],{"different quantity":1})
        self.assertEqual(x['entered'],0)
        self.assertEqual(x["lamports"],10000000)
    def test_no_sale(self):
        o,t,a=build()
        o.sales.clear()
        x=evaluate(o,t,a)
        self.assertEqual(x['unresolved'],1)
        self.assertIsNone(x["net"])
        self.assertIsNone(x['release']["flat_cash"])
        self.assertAlmostEqual(x['no_recovery'],-x['details'][0]["all_in"])
        self.assertEqual(x["remaining"],.42)
    def test_different_quantity_on_sale(self):
        o,t,a=build()
        n=next(iter(o.sales.values()))
        n["measurement"]["raw"]+=1
        x=evaluate(o,t,a)
        self.assertIsNone(x["net"])
        self.assertEqual(x["details"][0]["status"],"sale units changed")
    def test_missing_price_path(self):
        o,t,a=build()
        x=evaluate(o,t,Archive())
        self.assertIsNone(x["net"])
        self.assertEqual(x["unresolved"],1)
    def test_earlier_timestamp(self):
        o,t,a=build()
        r=next(iter(o.tickets.values()))
        x=evaluate(o,t,a,at=r["saved"]-1)
        self.assertIsNone(x["net"])
        self.assertEqual(x['entered'],0)
    def test_duplicate(self):
        o,t,a=build()
        x=evaluate(o,t+t,a)
        self.assertEqual((x['entered'],len(x['picks'])),(1,1))
    def test_no_multiple_positions(self):
        o,t,a=build()
        two=deepcopy(t[0])
        two["row"]["mint"]="B"*42
        two['at']+=1
        x=evaluate(o,t+[two],a)
        self.assertEqual(x["entered"],1)
        self.assertEqual(x["blocked"],{"occupied":1})
    def test_ineligible_ledger(self):
        o,t,a=build()
        with self.assertRaises(ValueError):simulate("sample",t,a,PRIMARY,"shared",15,cut=END,stream=o,envelope=True)
    def test_earlier_conservation(self):
        d=load(ROOT/"reportdata.json")
        d["generated"]=START-10
        x=compare(d)["rows"]
        self.assertEqual(len(x),64)
        for q in x:
            self.assertTrue(q["entered"]==q["closed"]+q["unresolved"]<=len(q["picks"]))
            self.assertTrue(sum(z["setup"]>0 for z in q["details"])<=1)
            if q["account"]=="original":self.assertEqual(q["setup"],0)
            if q["net"] is not None:self.assertAlmostEqual(sum(r["net"]for r in q["details"]),q["net"])
            for r in q["details"]:
                self.assertLessEqual(r["all_in"],r["cap"]+1e-10)
                self.assertLessEqual(r["cap"],.8000001)
                self.assertGreaterEqual(r["yes"],10)
            if q["unresolved"]:
                self.assertIsNone(q["net"])
                self.assertIsNone(q["release"]["returned_net"])
if __name__=="__main__":unittest.main()
