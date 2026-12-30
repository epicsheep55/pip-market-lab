"""PIP-414. Invented-only controls. No projection, operational reader or earlier results."""
from copy import deepcopy
from decimal import Decimal
from itertools import product
from pathlib import Path
from runpy import run_path
import unittest
import sys


LIB=run_path(str(Path(__file__).resolve().with_name("second.py")))
START=LIB["START"]
read,decode,wire=(LIB[k] for k in ("calculate","decode","canonical"))
TARGET=500000


def event(t,asset="A",p=TARGET,*,pool=None,source_time=0,guard=False,risk=False,usable=None,fee=30000):
    at=START+t
    floor=p-p//20
    why="approved" if risk else "cost" if usable is not None else "route_safety"
    return dict(asset=asset,pool=pool or asset+"-pool",at=at,
                migration_at=None if source_time is None else START+source_time,principal=p,
                dex=True,confirmed=True,source=True,same_mint=True,same_pool=True,covered=True,
                migration=True,rug=guard or risk,macro=risk,veto=not risk,quote=usable is not None,
                quote_reason="verified" if usable is not None else "safety",macro_reason=why,
                inferred=why,base="SOL",impact_kind="none",band="unknown",side="unknown",
                exit_skipped=False,route_also=False,fee=fee,amount=p if usable is not None else None,
                back=usable,threshold=floor+2*fee,ceiling=None if usable is None else (usable-floor)//2)


def packet(*items,pad=True):
    rows=list(deepcopy(items))
    if pad:
        for t in range(120,1800,120):
            rows.append(event(t,"gap"+str(t),750000,source_time=t-10))
        rows.append(event(1750,"end",750000,source_time=1740))
    labels={}
    for i,r in enumerate(rows):
        for k in ("asset","pool"):
            r[k]=labels.setdefault(r[k],len(labels)+1)
        r.update(i=i,cycle=i+1)
    return rows


class Boundaries(unittest.TestCase):
    def test_calendar_and_gaps(self):
        self.assertEqual((START,LIB["END"]),(1798592400,1798594200))
        reviews=packet(*(event(t,str(t),source_time=t-1) for t in [*range(90,1710,120),1710]),pad=False)
        self.assertEqual(read(reviews)["coverage"],
                         dict(ok=True,start_gap_s=90,end_gap_s=90,max_gap_s=120))
        for n,t in ((0,90.000001),(-1,1709.999999),(1,210.000001),(0,-1),(-1,1800)):
            altered=deepcopy(reviews)
            altered[n]["at"]=START+t
            with self.subTest(t=t),self.assertRaises(ValueError):
                read(altered)

    def test_start_end_and_empty(self):
        r=packet(event(0))
        r[-1]["at"]=Decimal(START)+Decimal("1799.999999")
        self.assertEqual(read(r)["coverage"]["start_gap_s"],0)
        self.assertEqual(read(r)["coverage"]["end_gap_s"],0.000001)
        for source in ([],None,{},[{}]):
            with self.assertRaises(ValueError):
                read(source)

    def test_pins_and_strict_bytes(self):
        for raw in (b'{"i":1,"i":2}',b'[Infinity]',b'[-Infinity]',b'[NaN]',b'{}[]',b'\xff',"[]"):
            with self.assertRaises(ValueError):
                decode(raw)
        g=LIB["_parser"].__globals__
        for name in ("PLAN","READER"):
            before=g[name]
            try:
                g[name]="0"*64
                with self.assertRaisesRegex(ValueError,"dependency changed"):
                    read(packet(event(0)))
            finally:
                g[name]=before

    def test_identity_and_order(self):
        for samples in ((event(1),event(0)),(event(0),event(1,"B",pool="A-pool"))):
            with self.assertRaises(ValueError):
                read(packet(*samples))
        rs=packet(event(0),event(0))
        rs[1]["cycle"]=1
        with self.assertRaises(ValueError):
            read(rs)
        other=packet(event(0),event(0,"B"))
        other[1]["cycle"]=1
        self.assertEqual(read(other)["exact50"]["markets"],2)

    def test_later_unpaired_review_cannot_escape_validation(self):
        base=packet(event(0),event(1),event(2,usable=467997))
        for k,bad in (("i",True),("pool",1),("asset",9),("cycle",1),("at",float("inf")),
                      ("veto",False),("macro_reason","approved"),("quote",False),
                      ("ceiling",0),("fee",True),("amount",0),("back",None),
                      ("impact_kind","above"),("extra",True)):
            rows=deepcopy(base)
            rows[2][k]=bad
            with self.subTest(field=k),self.assertRaises(ValueError):
                read(rows)

    def test_early_selection_independent_of_target_and_usable(self):
        r=read(packet(event(0,p=820000,risk=True), event(1,risk=True,usable=530001),event(2)))
        self.assertEqual(r["qualified"],[0,1])
        self.assertEqual(r["first"],0)
        self.assertFalse(r["first_50"] or r["first_usable"])
        self.assertEqual(r["pairs"][0]["first"],1)
        self.assertEqual((r["official_credit"],r["verified_trades"],r["live_authority"]),(0,0,False))

    def test_freshness_and_roles(self):
        for age in (90,"90.000001",None,-1,0):
            s=event(0,risk=True)
            s["migration_at"]=None if age is None else Decimal(START)-Decimal(str(age))
            v=read(packet(s))
            self.assertEqual(v["first"],0 if age in (0,90) else None)
            self.assertEqual(v["exact50"]["risk"],1)
        for name in ("dex","confirmed","source","same_mint","same_pool","covered","migration"):
            s=event(0,risk=True)
            s[name]=False
            self.assertIsNone(read(packet(s))["first"])


class Matches(unittest.TestCase):
    def test_direct_across_unrelated_markets_and_pool(self):
        v=read(packet(event(0),event(1,"B",820000),event(2,p=750000,pool="second"),event(3)))
        a=v["pairs"][0]
        self.assertEqual((a["first"],a["next"],a["kind"],a["elapsed_s"]),(0,3,"direct","3"))
        self.assertEqual(a["intervening"],[])
        self.assertEqual(a["other_sizes"],0)
        self.assertTrue(v["comparison"]["unresolved"])

    def test_switch_and_irrelevant_prefix_or_suffix(self):
        v=read(packet(event(0,p=750000),event(1),event(2,p=820000),event(3,"B"),
                      event(4,p=750000),event(5,p=820000),event(6),event(7,usable=528555)))
        a=v["pairs"][0]
        self.assertEqual((a["first"],a["next"],a["kind"]),(1,6,"switch"))
        self.assertEqual([q["i"] for q in a["intervening"]],[2,4,5])
        self.assertEqual(a["other_sizes"],2)
        self.assertEqual(v["returns"]["switch"]["intervening_visits"],3)
        self.assertEqual(v["comparison"]["missing"],1)
        self.assertEqual(v["comparison"]["later_target_reviews_not_paired"],1)
        self.assertEqual(v["exact50"]["quote"],1)
        self.assertEqual(v["returns"]["all"]["transitions"]["quote"]["any_pass"],0)

    def test_missing_second_is_not_a_switch(self):
        v=read(packet(event(0),event(1,p=750000),event(2,p=820000)))
        a=v["pairs"][0]
        self.assertEqual((a["next"],a["kind"],a["fields_changed"],a["time_only"]),(None,"missing",None,None))
        self.assertEqual([q["i"] for q in a["trailing_without_return"]],[1,2])
        self.assertEqual(v["comparison"]["switch"],0)
        self.assertTrue(v["comparison"]["unresolved"])

    def test_no_50_is_no_denominator(self):
        v=read(packet(event(0,p=750000),event(1,p=820000)))
        self.assertEqual(v["pairs"],[])
        self.assertEqual(v["exact50"]["rows"],0)
        self.assertTrue(v["comparison"]["unresolved"])

    def test_one_market_each_and_both_directions(self):
        v=read(packet(event(0),event(1,"B",risk=True,usable=529002),event(2,p=750000),
                      event(3,risk=True,usable=531002),event(4,"B"),event(5),event(6,"B")))
        self.assertEqual([(r["first"],r["next"]) for r in v["pairs"]],[(0,3),(1,4)])
        self.assertFalse(v["comparison"]["unresolved"])
        self.assertEqual(v["comparison"]["later_target_reviews_not_paired"],2)
        self.assertEqual(v["exact50"]["rows"],6)
        self.assertEqual(v["exact50"]["markets"],2)
        self.assertEqual(v["exact50"]["markets_by_stage"]["approved"],2)
        for role in ("risk","preliminary","quote","approved"):
            t=v["returns"]["all"]["transitions"][role]
            self.assertEqual((t["gained"],t["lost"],t["both"],t["neither"],t["any_pass"]),(1,1,0,0,2))

    def test_only_15_fields(self):
        fields=["market","migration","rug","macro","veto","quote","quote_reason","impact_kind",
                "band","side","route_also","exit_skipped","amount","fee","back"]
        pair=event(1,source_time=1)
        pair.update(base="USDC",inferred="market",macro_reason="route_no_sale")
        result=read(packet(event(0),pair))
        self.assertEqual(result["fields"],fields)
        self.assertEqual(result["pairs"][0]["fields_changed"],[])
        self.assertTrue(result["pairs"][0]["time_only"])
        q=read(packet(event(0),event(1)))
        self.assertEqual(q["returns"]["direct"]["unchanged"],1)
        self.assertEqual(q["returns"]["direct"]["time_only"],0)

    def test_market_and_evidence_clock_are_distinct(self):
        result=read(packet(event(0),event(91)))
        self.assertEqual(result["pairs"][0]["fields_changed"],["market"])
        self.assertFalse(result["pairs"][0]["clock_changed"])
        r=read(packet(event(0),event(1,source_time=None)))
        self.assertEqual(r["pairs"][0]["fields_changed"],["market"])
        self.assertFalse(r["pairs"][0]["time_only"])
        s=read(packet(event(0),event(1,source_time=1,fee=0)))
        self.assertEqual(s["pairs"][0]["fields_changed"],["fee"])
        self.assertFalse(s["pairs"][0]["time_only"])

    def test_quote_amount_not_principal_or_derived_threshold(self):
        r=read(packet(event(0,guard=True),event(1,guard=True,usable=480001,fee=0)))
        self.assertEqual(r["pairs"][0]["fields_changed"],["quote","quote_reason","amount","fee","back"])
        s=read(packet(event(0,usable=500001),event(1,usable=500002)))
        self.assertEqual(s["pairs"][0]["fields_changed"],["back"])

    def test_impact_and_missing_price_status(self):
        s=event(1)
        s.update(quote_reason="impact",impact_kind="above",band="1to2",side="buy",
                 route_also=True,exit_skipped=True)
        v=read(packet(event(0),s))
        self.assertEqual(v["pairs"][0]["fields_changed"],
                         ["quote_reason","impact_kind","band","side","route_also","exit_skipped"])

    def test_unedited_source_and_exact_elapsed(self):
        rows=packet(event(0.125),event(2.875))
        prior=deepcopy(rows)
        result=read(decode(wire(rows)))
        self.assertEqual(result,read(rows))
        self.assertEqual(rows,prior)
        self.assertEqual(result["pairs"][0]["elapsed_s"],"2.75")
        self.assertEqual(wire(result),wire(read(rows)))

    def test_all_two_size_sequences(self):
        # 64 complete sequences. Independent ordinal search with no knowledge of quotes.
        for sizes in product((500000,820000),repeat=6):
            v=read(packet(*(event(i,p=p) for i,p in enumerate(sizes))))
            choices=[i for i,p in enumerate(sizes) if p==500000]
            with self.subTest(sizes=sizes):
                self.assertEqual(len(v["pairs"]),int(bool(choices)))
                if choices:
                    a=v["pairs"][0]
                    self.assertEqual(a["first"],choices[0])
                    self.assertEqual(a["next"],choices[1] if len(choices)>1 else None)
                    self.assertEqual(a["kind"],"missing" if len(choices)<2 else
                                     "direct" if choices[1]==choices[0]+1 else "switch")


if __name__=="__main__":
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated
            and sys.flags.no_site and sys.flags.dont_write_bytecode and len(sys.argv)==1):
        raise SystemExit("Use Python 3.12 -B -I -S with no extra arguments.")
    unittest.main()
