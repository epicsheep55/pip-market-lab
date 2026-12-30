"""Pure offline snapshot and public-projection checks."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from copy import deepcopy
from dataclasses import replace
from itertools import permutations
import unittest
import json
from screen import Quote, Market, Budget, screen
from invented import NOW, snapshot
from preview import card


class Intake(unittest.TestCase):
    def setUp(self):
        self.q = Quote("Venue", "NAME-USDC", NOW, 999, 1001, 620_000, 620_000, 10**12)
        self.m = Market("issuer.A", "sector", "USDC", 620_000)
        self.base = dict(catalog={(self.q.venue, self.q.pair): self.m},
                         providers={"Venue": Budget(3)}, now=NOW)

    def run_one(self, quotes=None, **changes):
        return screen([self.q] if quotes is None else quotes, **{**self.base, **changes})

    def test_edges(self):
        for age in [0,60]:
            got = self.run_one([replace(self.q, at=NOW-age)],last={"issuer.A":NOW-300})
            self.assertEqual(got['counts']['selected'],1)
        for age in [-1,61]:
            self.assertEqual(self.run_one([replace(self.q,at=NOW-age)])["rejects"],{"time":1})
        self.assertEqual(self.run_one(last={"issuer.A":NOW-299})["rejects"],{"cooldown":1})
        self.assertEqual(self.run_one(capacity=0)["rejects"],{"capacity":1})
        self.assertEqual(self.run_one(ticket=619999)["rejects"],{"minimum":1})
        self.assertEqual(self.run_one(ticket=620001)["rejects"],{"depth":1})

    def test_integer_spread(self):
        form = replace(self.q,bid=999*10**22,ask=1001*10**22)
        self.assertTrue(self.run_one([form])["shortlist"])
        for q in (replace(form,bid=form.bid-1), replace(form,ask=form.ask+1)):
            self.assertEqual(self.run_one([q])["rejects"],{"spread":1})

    def test_precedence(self):
        old = replace(self.q,at=NOW-1)
        for rows in permutations([self.q, replace(self.q,bid=999.),self.q,old]):
            got=self.run_one(rows)
            self.assertEqual(got["rejects"],{"older":1,"conflict":3})
            self.assertFalse(got["shortlist"])
            card(got,NOW,NOW,"invented")
        got=self.run_one([old,replace(self.q, ask=None)])
        self.assertEqual(got["rejects"],{"older":1,"amounts":1})

    def test_resolved_by_newer(self):
        old=replace(self.q,at=NOW-1)
        for rows in permutations([old,replace(old,bid=991),self.q,self.q]):
            got=self.run_one(rows)
            self.assertEqual(got["rejects"],{"older":2,"duplicate":1})
            self.assertEqual(got["counts"]["pairs"],1)
            card(got,NOW,NOW,"invented")

    def test_no_ticker_merge(self):
        other=replace(self.q,venue="V2")
        meta={**self.base["catalog"],("V2",other.pair):replace(self.m,asset="issuer.B")}
        inputs={"catalog":meta,"providers":{"V2":Budget(1),"Venue":Budget(1)}}
        got=self.run_one([self.q,other],**inputs)
        self.assertEqual(got["counts"]["selected"],2)
        meta[("V2",other.pair)]=self.m
        self.assertEqual(self.run_one([self.q,other],**inputs)["rejects"],{"alias":1})
        meta[("V2",other.pair)]=replace(self.m,group="different")
        self.assertEqual(self.run_one([self.q,other],**inputs)["rejects"],{"classification":2})

    def test_aggregate_allowlist(self):
        got=self.run_one()
        base=card(got,NOW,NOW,"invented")
        text=json.dumps(base)
        for field in ("issuer.A","USDC","sector","NAME","shortlist","Venue"):
            self.assertNotIn(field,text)
        for path,value in [(("research_only",),False), (("counts","fresh"),0),
                           (("counts","selected"),True), (("used","Venue"),2),
                           (("shortlist",0,"at"),NOW+2), (("wallet",),"unsupported"),
                           (("rejects","unapproved"),1),(("shortlist",0,"side"),"BUY")]:
            case=deepcopy(got)
            item=case
            for field in path[:-1]:
                item=item[field]
            item[path[-1]]=value
            with self.assertRaises(ValueError):
                card(case,NOW,NOW,"invented")
        for label in ["",None,"live","trade"]:
            with self.assertRaises(ValueError):
                card(got,NOW,NOW,label)

    def test_quota_and_rotation(self):
        args=snapshot(1_000,"noisy")
        rows=[]
        for turn in range(9):
            got=screen(**{**args,"capacity":1},turn=turn)
            rows.append(got["shortlist"][0]["group"])
            self.assertEqual(got["used"]["E"]+got["used"]["F"],0)
            card(got,NOW,NOW,"invented")
        self.assertEqual(len(set(rows)),9)
        for v,b in list(args["providers"].items()):
            args["providers"][v]=replace(b,slots=int(v in ("A","B")))
        got=screen(**args)
        self.assertEqual(got["counts"]["selected"],2)
        self.assertEqual(got["rejects"]["budget"],got["counts"]["waiting"]-2)
        card(got,NOW,NOW,"historical")

    def test_stale_permutation(self):
        args=snapshot(1_000,"large")
        a=screen(**args)
        args["quotes"].reverse()
        b=screen(**args)
        self.assertEqual(a,b)
        a=screen(**{**args,"now":NOW+61})
        self.assertEqual(a["counts"]["fresh"],sum(
            x.at==NOW+1 and x.venue in ("A","B","C","D") for x in args["quotes"]))
        self.assertFalse(screen(**{**args,"now":NOW+62})["shortlist"])

    def test_global_parameters(self):
        for bad in [dict(catalog=[]),dict(last={"x":0}),dict(last={"x":True}),
                    dict(last={"x":-1}),dict(ticket=False),dict(now=None),dict(capacity=True),
                    dict(providers={"Venue":Budget(1,denied=0)}),dict(providers={"x":Budget(-1)}),
                    dict(turn=10**9+1),dict(quotes=[self.q]*100001)]:
            with self.assertRaises(ValueError):
                self.run_one(**bad)

if __name__=="__main__":
    unittest.main()
