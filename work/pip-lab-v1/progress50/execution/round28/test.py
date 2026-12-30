"""Invented cases. No scanner, source projection or individual market data."""
import json
from pathlib import Path
import sys
assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
assert sys.version_info[:2]==(3,12)
sys.path.insert(0,str(Path(__file__).resolve().parent))
import impact as a
sys.path.pop(0)


def examples():
    rows=[]
    for i,offset in enumerate((90,210,330,450,510,550)):
        now=a.prior.START+offset
        rows.append(dict(i=i,at=now,cycle=i+1,asset=1,pool=2,dex=True,confirmed=True,
            source=True,same_mint=True,same_pool=True,covered=True,migration_at=now-90,
            migration=True,rug=True,macro=False,veto=True,principal=500000,amount=None,
            quote=False,back=None,fee=20000,threshold=515000,ceiling=None,macro_reason="route_impact",
            inferred="route_impact",quote_reason="impact",base="SOL",side="buy",impact_kind="above",
            band="1to2",exit_skipped=True,route_also=False))
    rows[0].update(rug=False,side="unknown",band="unknown",exit_skipped=False,impact_kind="none",
                   quote_reason="safety",macro_reason="route_safety",inferred="route_safety")
    rows[2].update(principal=750000,threshold=752500,route_also=True)
    rows[3].update(quote=True,amount=500000,back=515000,ceiling=20000,veto=False,macro=True,
                   quote_reason="verified",macro_reason="approved",inferred="approved",
                   side="unknown",band="unknown",impact_kind="none",exit_skipped=False)
    rows[4].update(asset=3,pool=4,base="USDC",side="sale",exit_skipped=False,
                   impact_kind="boundary",band="le1")
    rows[5].update(asset=3,pool=4,base="USDC",side="sale",exit_skipped=False,band="5to10")
    return rows


def run():
    cases=[]
    def passed(name,result):
        assert result and name not in cases,name
        cases.append(name)
    def read(rows):
        return a.evaluate(json.dumps(rows).encode())
    def denied(name,raw):
        try:
            a.evaluate(raw)
        except ValueError:
            passed(name,True)
        else:
            raise AssertionError(name)

    result=read(examples())
    full,g,t=(result[k] for k in ("all","guard","guard50"))
    seen=full["within_group"]
    passed("window",result["coverage"]["ok"] and result["coverage"]["max_gap_seconds"]==120)
    passed("macro independent",g["rows"]==5 and g["macro_yes"]==1)
    passed("separate sizes",full["pool_sizes"]==3 and full["distinct_markets"]==2 and t["pool_sizes"]==2)
    passed("distinct within target",t["rows"]==4 and t["usable"]==1 and t["exit_skipped"]==1)
    passed("threshold",t["cost_threshold_met"]==1 and seen["keys_first_threshold_pass_later"]==1)
    passed("later quote",seen["keys_first_price_later"]==1 and seen["later"]["usable"]==1)
    passed("new risk eligibility",seen["keys_first_guard_later"]==seen["keys_first_macro_yes_later"]==1)
    passed("first before filtering",t["first_before_filter"]["rows"]==1 and t["keys_hidden_by_filtering_later"]==1)
    passed("first after filtering",t["within_group"]["first"]["rows"]==2)
    passed("distinct changes",seen["repeated_keys"]==2 and seen["changed_later_rows"]==3)
    passed("compound kept separate",g["category"]["mixed_route_impact"]==1)
    passed("direction and rounding",t["category"]==dict(above_buy=1,above_sale=1,boundary=1,none=1))
    passed("unknown omitted",seen["keys_first_known_leg_later"]==seen["keys_first_known_band_later"]==1)
    passed("zero authority",not result["approval_granted"] and result["forward_trades"]==0)
    for k,expected in (("missing","missing"),("invalid","invalid"),("unclear","unclear")):
        rows=examples()
        rows[1].update(impact_kind=k,side="unknown",band="unknown")
        passed(k,read(rows)["guard50"]["category"][expected]==1)
    rows=examples()
    rows[1]["band"]="le1"
    passed("no rounded breach",read(rows)["all"]["category"]["conflicting_band"]==1)
    rows=examples()
    rows[1]["side"]="unknown"
    passed("no invented leg",read(rows)["all"]["category"]["above_unknown"]==1)
    rows=examples()
    rows[1]["at"]+=1
    passed("gap",not read(rows)["coverage"]["ok"])
    passed("empty",not read([])["coverage"]["ok"])
    for field,value in (("side","arbitrary"),("impact_kind","above?"),("band","?"),("base","USD"),
                        ("route_also",1),("exit_skipped",True),("at",a.prior.END),("i",9),
                        ("cycle",1),("fee",False),("threshold",515001),("ceiling",19999),("extra",1)):
        rows=examples()
        rows[3][field]=value
        denied("invalid "+field,json.dumps(rows).encode())
    denied("duplicate",json.dumps(examples()).encode().replace(b'"i": 0',b'"i": 0,"i": 0',1))
    print(json.dumps(dict(synthetic=len(cases),observations=0)))


if __name__=="__main__":
    run()
