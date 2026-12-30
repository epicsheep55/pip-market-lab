"""Synthetic PIP-401 tests only. No file paths to actual input or outcomes."""
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
from runpy import run_path
import sys
import unittest


R = run_path(str(Path(__file__).resolve().with_name("second.py")))
START, END = R["START"], R["END"]
calculate, decode, verify, wire = (R[k] for k in ("calculate","decode","verify","canonical"))


def event(offset, cycle, n=1, size=500000, source=0, quote=None, approved=False, **updates):
    # All labels, times and amounts here are constructed test values.
    at = START + offset
    migration_at = None if source is None else START + source
    floor = size-size//20
    reason = "approved" if approved else "cost" if quote is not None else "route_safety"
    r = dict(cycle=cycle,asset=n*2-1,pool=n*2,principal=size,at=at,migration_at=migration_at,
             dex=True,confirmed=True,source=True,same_mint=True,same_pool=True,covered=True,
             migration=True,rug=approved or quote is not None,macro=approved,veto=not approved,
             quote=quote is not None,quote_reason="verified" if quote is not None else "safety",
             macro_reason=reason,inferred=reason,base="SOL",impact_kind="none",band="unknown",
             side="unknown",route_also=False,exit_skipped=False,fee=30000,threshold=floor+60000,
             amount=size if quote is not None else None,back=quote,
             ceiling=(quote-floor)//2 if quote is not None else None)
    r.update(updates)
    return r


def batch(*events, pad=True):
    rows = deepcopy(list(events))
    if pad:
        last = max((r["cycle"] for r in rows),default=0)
        n = max((r["pool"]//2 for r in rows),default=0)
        for t in (120,240,360,480,540):
            last += 1
            n += 1
            rows.append(event(t,last,n=n,source=t-1))
    for i,r in enumerate(rows):
        r["i"]=i
    return rows


def members(groups):
    return [g["indices"] for g in groups]


class Source(unittest.TestCase):
    def test_bounds_and_coverage(self):
        self.assertEqual((START, END),(1798590900,1798591500))
        cases = batch(*(event(t,j+1,n=j+1,source=t-2) for j,t in
                        enumerate((90,210,330,450,510))),pad=False)
        self.assertEqual(calculate(cases)["coverage"],
                         dict(ok=True,start_gap_s=90,end_gap_s=90,max_gap_s=120))
        for idx, t in ((0,90.000001),(-1,509.999999),(1,210.000001),(0,-1),(-1,600)):
            rows = deepcopy(cases)
            rows[idx]["at"] = START+t
            with self.subTest(offset=t), self.assertRaises(ValueError):
                calculate(rows)

    def test_first_and_exclusive_final(self):
        rows=batch(event(0,1))
        rows.append(dict(event(599.999999,7,7,source=599),i=6))
        self.assertEqual(calculate(rows)["coverage"]["start_gap_s"],0)
        rows[-1]["at"]=END
        with self.assertRaises(ValueError):
            calculate(rows)

    def test_decoder_and_unchanged_values(self):
        rows=batch(event(0.125,1),event(4.125,2))
        encoded=wire(rows)
        self.assertEqual(wire(decode(encoded)),encoded)
        self.assertEqual(calculate(decode(encoded))["model"]["rows"],rows)
        for corrupt in (encoded.replace(b'"i":0', b'"i":0,"i":0'),
                        encoded.replace(b"1798590900.125", b"1798590900.1250000001"),
                        encoded.replace(b"1798590900.125", b"1798590900125e-3"),
                        b'[NaN]', b'[Infinity]', b'[-0]', b'\xff', b'[]', [], b'{}'):
            with self.assertRaises(ValueError):
                decode(corrupt)

    def test_malformed_rows_cannot_disappear(self):
        source=batch(event(0,1), event(1,2))
        for k in source[1]:
            broken=deepcopy(source)
            del broken[1][k]
            with self.subTest(missing=k),self.assertRaises(ValueError):
                calculate(broken)
        for key,bad in (("i",True),("cycle",1),("asset",True),("pool",1),("at",False),
                        ("at",START),("migration_at",float("inf")),("band","gt10"),
                        ("rug",1),("macro",True),("veto",False),("back",100),
                        ("principal",500000.0),("fee",False),("threshold",0),
                        ("quote_reason","bogus"),("unexpected",0)):
            broken=deepcopy(source)
            broken[1][key]=bad
            with self.subTest(k=key),self.assertRaises(ValueError):
                calculate(broken)

    def test_order_identity_and_duplicate(self):
        cases = ((event(2,1),event(1,2,n=2)),
                 (event(0,1),event(1,1,size=750000)),
                 (event(0,2),event(1,1,n=2)),
                 (event(0,1),event(1,2,n=3)),
                 (event(0,1),event(1,2,n=2,pool=2)),
                 (event(0,1),event(1,2,n=2,asset=2,pool=3)))
        for items in cases:
            with self.assertRaises(ValueError):
                calculate(batch(*items))
        tie=batch(event(1,1),event(1,1,n=2))
        self.assertEqual(calculate(tie)["model"]["rows"],tie)

    def test_unsupported_fee_and_price_evidence(self):
        rows=batch(event(0,1,quote=463999))
        self.assertEqual(rows[0]["ceiling"],-5501)
        self.assertEqual(calculate(rows)["qualification"]["all"]["usable"],1)
        for field,value in (("ceiling",-5500),("amount",123456),("quote_reason","impact"),
                            ("base","other"),("side","buy"),("exit_skipped",True),
                            ("quote",False),("back",0),("fee",True)):
            broken=deepcopy(rows)
            broken[0][field]=value
            with self.subTest(k=field),self.assertRaises(ValueError):
                calculate(broken)


class Logic(unittest.TestCase):
    def test_interleaving_and_first_seen_views(self):
        rows=batch(event(0,1),event(1,1,2),event(2,2),event(3,2,2),event(4,3))
        output=calculate(rows)
        model=output["model"]
        self.assertEqual(members(model["groups"])[:5],[[0],[1],[2],[3],[4]])
        self.assertEqual(members(model["tracks"][0]["groups"]),[[0,2,4]])
        self.assertEqual(members(model["tracks"][1]["groups"]),[[1,3]])
        self.assertEqual(output["readings"][4]["prior"],2)
        a,b=output["views"]["global_view"],output["views"]["selected_total"]
        self.assertEqual((a["rows"],a["groups"],a["joined"]),(10,10,0))
        self.assertEqual((b["rows"],b["groups"],b["multirow_groups"],b["members"],b["singletons"],b["joined"]),
                         (10,7,2,5,5,3))

    def test_unchanged_runs_and_cycle_break(self):
        output=calculate(batch(event(0,1),event(1,2),event(2,4),event(3,5),event(4,6)))
        self.assertEqual(members(output["model"]["groups"])[:2],[[0,1],[2,3,4]])
        g=output["views"]["global_view"]
        self.assertEqual((g["rows"],g["multirow_groups"],g["members"],g["joined"],g["singletons"]),
                         (10,2,5,3,5))

    def test_amount_switch_and_gap_do_not_join(self):
        data=calculate(batch(event(0,1),event(1,2,size=750000),event(2,3),event(3,4)))
        a,b=data["model"]["tracks"][:2]
        self.assertEqual(members(a["groups"]),[[0],[2,3]])
        self.assertEqual(members(b["groups"]),[[1]])
        self.assertEqual([r["prior"] for r in data["readings"][:4]],[None,None,0,2])

    def test_fee_change_then_reversion(self):
        data=calculate(batch(event(0,1),event(1,2,fee=0,threshold=475000),
                             event(2,3),event(3,4),event(4,5)))
        self.assertEqual(members(data["model"]["groups"])[:4],[[0],[1],[2],[3,4]])
        for i in (1,2):
            self.assertEqual(data["readings"][i]["changed"],["fee","threshold"])
            self.assertEqual(data["readings"][i]["state"],"changed")

    def test_first_approved_before_amount_or_price(self):
        data=calculate(batch(event(0,1,size=750000,approved=True),event(1,2,approved=True,quote=540000),
                             event(2,3,approved=True,quote=540000)))
        decision=data["qualification"]
        self.assertEqual(decision["first"],0)
        self.assertFalse(decision["first_50"] or decision["first_usable"])
        self.assertEqual(decision["qualified"],[0,1,2])
        self.assertEqual(decision["exact50"]["usable"],2)
        self.assertEqual(members(data["model"]["groups"])[:3],[[0],[1],[2]])
        self.assertEqual(decision["official_credit"],0)
        self.assertFalse(decision["live_authority"] or decision["verified_trades"])

    def test_approval_requires_fresh_evidence_and_no_veto(self):
        for field in ("dex","confirmed","source","same_mint","same_pool","covered","migration"):
            item=event(0,1,approved=True)
            item[field]=False
            result=calculate(batch(item))
            self.assertIsNone(result["qualification"]["first"])
            self.assertEqual(result["qualification"]["all"]["both_risk"],1)
        r=calculate(batch(event(0,1,quote=490000),event(1,2,quote=490000),event(2,3,quote=492000)))
        self.assertEqual([a["state"] for a in r["readings"][:3]],["usable"]*3)
        self.assertEqual(r["readings"][2]["changed"],["back","ceiling"])
        self.assertIsNone(r["qualification"]["first"])

    def test_source_time_and_aging(self):
        data=calculate(batch(event(1,1),event(90,2),event(90.000001,3),event(91,4,source=None),
                             event(92,5,source=None),event(93,6,source=99)))
        self.assertEqual(members(data["model"]["groups"])[:5],[[0,1],[2],[3],[4],[5]])
        self.assertEqual([r["freshness"] for r in data["readings"][:6]],
                         ["fresh","fresh","stale","unknown","unknown","unknown"])
        self.assertEqual(data["readings"][2]["changed"],["freshness"])
        self.assertEqual(data["readings"][3]["changed"],["migration_at","freshness"])
        self.assertEqual(data["readings"][5]["changed"],["migration_at"])

    def test_unknown_provider_result(self):
        for label in ("missing","timeout","throttled","no_quote","http","expired","availability","deferred"):
            options=dict(quote_reason=label,macro_reason="route_"+label,inferred="route_"+label)
            result=calculate(batch(event(0,1,**options),event(1,2,**options)))
            self.assertEqual(members(result["model"]["groups"])[:2],[[0],[1]])
            self.assertEqual([r["state"] for r in result["readings"][:2]],["unknown","unknown"])

    def test_impact_and_grade_changes(self):
        options=dict(rug=True,quote_reason="impact",macro_reason="route_impact",inferred="route_impact",
                     impact_kind="above",band="1to2",side="buy",exit_skipped=True)
        data=calculate(batch(event(0,1),event(1,2,**options),event(2,3,**options),event(3,4,**options)))
        self.assertEqual(data["readings"][1]["changed"],
                         ["rug","exit_skipped","quote_reason","macro_reason","inferred","impact_kind","band","side"])
        self.assertEqual(members(data["model"]["groups"])[:3],[[0],[1],[2,3]])
        self.assertEqual(data["qualification"]["all"]["preliminary"],3)

    def test_compared_artifact_catches_mutations(self):
        original=calculate(batch(event(0,1),event(1,2),event(2,3,quote=485001)))
        expected=wire(original)
        candidate=deepcopy(original["model"])
        self.assertTrue(verify(original,candidate)["agree"])
        for location,bad in ((("version",),True),(("rows",0,"i"),False),(("rows",2,"quote"),False),
                             (("rows",0,"at"),START+1),(("groups",0,"indices"),[0]),
                             (("groups",1,"prior"),None),(("groups",1,"changed"),[]),
                             (("tracks",0,"groups",0,"state"),"unknown"),(("totals","joined"),0)):
            altered=deepcopy(candidate)
            cell=altered
            for k in location[:-1]:
                cell=cell[k]
            cell[location[-1]]=bad
            with self.subTest(location=location),self.assertRaises(ValueError):
                verify(original,altered)
        self.assertEqual(wire(original),expected)


if __name__=="__main__":
    if not (__debug__ and sys.version_info[:2] == (3,12) and sys.flags.isolated
            and sys.flags.no_site and sys.flags.dont_write_bytecode and len(sys.argv)==1):
        raise SystemExit("Use Python 3.12 -B -I -S with no arguments.")
    unittest.main()
