"""Sealed fixtures for the offline opportunity comparison. No network or trading state."""
from dataclasses import replace
from types import MappingProxyType
import unittest

from edge_compare import (Feature, Mark, Sample, compare, endpoint, replacement_selector, path_coverage,
                          episodes, measure, _audited, AGENTS, VETOES)


K=("mint","pool","pumpswap","quote")
a=Feature(10,1_000.0,K,996.0,1.0,
    frozenset(VETOES|{"POSITION_SIZER","LIQUIDITY_WARDEN","EXIT_MANAGER"}),
    False,1_000_000,970_000,150_000,6_000.0,MappingProxyType({}))


def fixture(marks=(), anchors=(a,), split=2050, end=2500, seen=()):
    return Sample({}, list(anchors), {K:list(marks)},frozenset(seen),end,split,end)


def market(t=1301,p=1.0,observed=None,**kw):
    return Mark(float(t),K,t if observed is None else observed,p,**kw)


def approved_row():
    base = {
        "at":1_000.0,"mint":"mint","price":1.0,"source":"live","mode":"live",
        "cycle":100, "roster":"flip12-v1","faults":[],"event":"skip",
        "approved":False,"vetoes":[],"yes":8,"amount":1.0,"reference_only":False,
        "quote_coverage":True,"plan":{"amount":1.0,"gas_usd":.003,"slippage_pct":.5},
        "evidence":dict(mint="mint",pair="pool",dex_id="pumpswap",quote_mint="quote",
                       source="live",observed_at=996,price=1.,impact_pct=.78,
                       entry_quote_raw=1_000_000,tokens_quote_raw=150_000,
                       return_quote_raw=970_000,quote_status="verified",quote_full=True,
                       quote_at=997,exit_quote_at=998,quote_pool="pool",quote_mint_in_scope="mint")}
    missed={"TG_SCANNER","DEV_WATCHER","X_SENTIMENT","WHALE_TRACKER"}
    base["votes"]=[dict(agent=k,vote="NO" if k in missed else "YES",
                        confidence=70,reason="fixture") for k in AGENTS]
    return base


class InputChecks(unittest.TestCase):
    def test_cohort_refuses_reference_size_or_failed_role(self):
        r=approved_row()
        self.assertIsNotNone(_audited(r)[1])
        self.assertIsNone(_audited(dict(r,reference_only=True))[1])
        for field,value in (("vetoes",["RUG_GUARD"]),("approved",True),("faults",["x"]),
                            ("yes",9),("cycle",True),("price",2.0)):
            self.assertIsNone(_audited(dict(r,**{field:value})))
        for k in ("MACRO_CHIEF","RUG_GUARD","POSITION_SIZER","LIQUIDITY_WARDEN","EXIT_MANAGER"):
            modified=approved_row()
            next(v for v in modified["votes"] if v["agent"]==k)["vote"]="NO"
            modified.update(yes=7,vetoes=[k] if k in VETOES else [])
            self.assertIsNone(_audited(modified)[1])

    def test_quote_validation(self):
        for k,v in (("quote_pool","other"),("impact_pct",1.01),
                    ("quote_at",900),("entry_quote_raw",900000),
                    ("return_quote_raw",955999),("quote_full",False)):
            r=approved_row()
            r["evidence"][k]=v
            self.assertIsNone(_audited(r)[1])

    def test_quoted_gap_no_double_charge(self):
        self.assertAlmostEqual(a.gap_pct,3.6)
        self.assertAlmostEqual(a.markup_pct,100*(1.006/.97-1))
        values=measure(fixture([market()]),[a],300,2500)
        self.assertAlmostEqual(values["constant_terms_proxy_pct"]["median"],-3.6)
        self.assertEqual(values["above_modeled_cost"],0)

    def test_replacements_preserve_required_roles_and_count_exactly_once(self):
        _,eight,*_= _audited(approved_row())
        with self.assertRaises(ValueError):
            replacement_selector({"RUG_GUARD":lambda _:True})
        with self.assertRaises(ValueError):
            replacement_selector({"MACRO_CHIEF":lambda _:True})
        one=replacement_selector({"TG_SCANNER":lambda _:True,"X_SENTIMENT":lambda _:None})
        two=replacement_selector({"TG_SCANNER":lambda _:True,"X_SENTIMENT":lambda _:True})
        self.assertFalse(one(eight))
        self.assertTrue(two(eight))
        self.assertFalse(two(replace(eight,yes=eight.yes-{"RUG_GUARD"})))
        # Existing YES is replaced. A new vote cannot count twice.
        self.assertFalse(two(replace(eight,yes=eight.yes-{"MIGRATION"}|{"TG_SCANNER"})))

    def test_unobserved_path_is_not_a_successful_exit(self):
        marks=[market(t=a.at+k*60+1) for k in range(1,16)]
        full=path_coverage(fixture(marks),[a],2500)
        self.assertEqual(full["all_minutes_have_marks"],1)
        self.assertEqual(full["exact_quantity_screen"],0)
        self.assertEqual(path_coverage(fixture(marks[1:]),[a],2500)["all_minutes_have_marks"],0)
        self.assertEqual(path_coverage(fixture(marks),[a],1959)["due"],0)

    def test_future_timestamp_not_passed_to_research_selector(self):
        r=approved_row()
        r["evidence"].update(flow_at=1001)
        self.assertNotIn("flow_at",_audited(r)[1].signals)

    def test_rollover_rejects_mismatched_timestamp(self):
        r=approved_row()
        r["evidence"]["observed_at"]=1_001
        self.assertIsNone(_audited(r))

    def test_never_include_identity_fields_or_text(self):
        r=approved_row()
        r["evidence"].update(creator="other",x_link="private",notes=["string"])
        self.assertFalse({"creator","x_link","notes"} & _audited(r)[1].signals.keys())

    def test_mutation_attempt(self):
        def mutate(feature):
            feature.signals['whale_wallets']=3
            return True
        with self.assertRaises(TypeError):
            compare(fixture(),mutate)
        with self.assertRaises(TypeError):
            compare(fixture(),lambda _:1)


class OutcomeChecks(unittest.TestCase):
    def test_nonoverlap_by_mint_including_any_pool(self):
        b=replace(a,at=a.at+959,market=("mint","another","pumpswap","quote"))
        c=replace(a,at=a.at+960)
        d=replace(a,market=("other","pool","pumpswap","quote"),at=a.at+123)
        self.assertEqual(episodes([a,c,b,d]),[a,d,c])
        self.assertEqual(episodes([a,c,b,d],True),[a,d])

    def test_same_minute_both_clocks_earliest_valid_only(self):
        s=fixture([market(1301,1.5,1299),market(1302,.9,1300),
                   market(1305,2.),market(1360,1.4)])
        self.assertEqual(endpoint(s,a,300,1360)[1].price,.9)
        self.assertEqual(endpoint(s,a,300,1359)[0],"pending")
        self.assertEqual(endpoint(fixture([market(1360)]),a,300,1360)[0],"missing")

    def test_different_pool_not_an_exit(self):
        other=replace(a,market=("mint","other","pumpswap","quote"))
        self.assertEqual(endpoint(fixture([market()]),other,300,2400)[0],"missing")

    def test_partial_and_unavailable_results(self):
        pending=measure(fixture([market()]),[a],300,1359.999)
        self.assertEqual(pending["not_due"],1)
        self.assertIsNone(pending["coverage_pct"])
        absent=measure(fixture(),[a],300,1360)
        self.assertEqual(absent["missing_due"],1)
        self.assertIsNone(absent["constant_terms_proxy_pct"])
        self.assertEqual(absent["proxy_win_rate_ignorance_interval_pct"],[0,100])

    def test_quantity_bound(self):
        for q, valid, exact in ((150_000,True,True),(149_999,True,False),(150_000,False,False)):
            s=fixture([market(valid_quote=valid,quantity=q,exit_at=1300.2)])
            self.assertEqual(endpoint(s,a,300,2400)[2:],(valid,exact))
        s=fixture([market(valid_quote=True,quantity=a.quantity,exit_at=1299)])
        self.assertEqual(endpoint(s,a,300,2400)[2:],(False,False))

    def test_split_purge_and_new_mints(self):
        other=replace(a,market=("other","pool","pumpswap","quote"),at=1980)
        two=replace(a,at=2200)
        s=fixture([],anchors=(a,other,two),seen=["mint"],end=3400)
        r=compare(s,lambda a:True)
        self.assertEqual([r[k]["count"]for k in ("before_split","after_split","after_split_new_mint_only")],[1,1,0])
        self.assertEqual(r["embargoed"],1)
        self.assertIsNone(r["realized_net_profit"])
        self.assertFalse(r["out_of_sample_edge_proven"])

    def test_positive_raw_below_costs(self):
        s=fixture([market(p=1.03)])
        m=measure(s,[a],300,2400)
        self.assertEqual((m["higher_marks"],m["above_modeled_cost"]),(1,0))

    def test_observed_win_is_not_a_fill(self):
        s=fixture([market(p=1.10)])
        m=measure(s,[a],300,2400)
        self.assertEqual((m["higher_marks"],m["above_modeled_cost"]),(1,1))
        self.assertEqual(m["realized_exit_observations"],0)


if __name__=="__main__":
    unittest.main()
