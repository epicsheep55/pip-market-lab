"""Invented conditions only. Does not open any observation file."""
import json
from pathlib import Path
import sys
assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
assert sys.version_info[:2]==(3,12)
sys.path.insert(0,str(Path(__file__).resolve().parent))
import diagnose as d
sys.path.pop(0)


def fixture():
    rows=[]
    for i,n in enumerate((90,210)):
        rows.append(dict(i=i,at=d.START+n,migration_at=d.START+n-90,cycle=i+1,
            asset=1,pool=2,dex=True,confirmed=True,source=True,same_mint=True,
            same_pool=True,covered=True,migration=True,rug=True,macro=False,veto=True,
            quote=False,amount=None,principal=500000,fee=20000,back=None,
            macro_reason="route_timeout",quote_reason="timeout",inferred="route_timeout",
            threshold=515000,ceiling=None))
    rows[1].update(quote=True,amount=500000,back=515000,ceiling=20000,macro_reason="market",
                   inferred="approved",quote_reason="verified")
    return rows


def run():
    passed=[]
    def test(name,ok):
        assert name not in passed and ok,name
        passed.append(name)
    def read(rows):
        return d.evaluate(json.dumps(rows).encode())
    def refuse(name,raw):
        try:
            d.evaluate(raw)
        except ValueError:
            test(name,True)
        else:
            raise AssertionError(name)
    x = read(fixture())
    g = x["market_migration_rug"]
    test("macro failures stay in denominator",g["rows"]==2 and g["vetoed"]==2 and g["macro_yes"]==0)
    test("coverage boundary",x["coverage"]["ok"])
    test("conditional equality",g["threshold_met"]==1 and g["threshold_missed"]==0)
    test("missing price stays missing",g["usable"]==1 and g["missing_price_reasons"]=={"timeout":1})
    test("category disagreement",g["category_matches"]==1 and g["differences"]==
         [dict(recorded="market",reconstructed="approved",count=1)])
    test("neutral reference",x["neutral_50c_2c"]==dict(threshold=515000,ceiling=None,
         neutral_gap=-15000,neutral_ceiling=12500,actual_gap=None))
    test("no action",x["forward_trades"]==0 and not x["approval_granted"])
    rows=fixture()
    rows[1].update(back=460000,ceiling=-7500,macro_reason="cost",inferred="cost")
    g=read(rows)["market_migration_rug"]
    test("negative fee cap",g["threshold_missed"]==1 and g["ceiling_below_zero"]==1)
    rows=fixture()
    rows[1].update(macro=True,macro_reason="approved",veto=False)
    test("macro yes visible",read(rows)["market_migration_rug"]["macro_yes"]==1)
    rows=fixture()
    rows[0].update(principal=800000,threshold=800000)
    test("no size substitution",len(read(rows)["all_rows"]["prices_by_size_and_fee"])==2)
    for field in ("migration","rug"):
        rows=fixture()
        rows[1][field]=False
        x=read(rows)
        test("pre-vote "+field,x["market_before_votes"]["rows"]==2 and x["market_migration_rug"]["rows"]==1)
    for field in d.MARKET:
        rows=fixture()
        rows[1][field]=False
        test("market "+field,read(rows)["market_before_votes"]["rows"]==1)
    for name,at in (("missing",None),("stale",d.START+119.9999),("future",d.START+211)):
        rows=fixture()
        rows[1]["migration_at"]=at
        test(name,read(rows)["market_before_votes"]["rows"]==1)
    for name,index,delta in (("late start",0,1),("early end",1,-1),("internal gap",0,-1)):
        rows=fixture()
        rows[index]["at"]+=delta
        test(name,not read(rows)["coverage"]["ok"])
    for k,v in (("i",0),("at",d.END),("cycle",1),("asset",0),("pool",4),("veto",False),
                ("principal",True),("fee",-1),("amount",499999),("threshold",514999),
                ("ceiling",20001),("back",None),("quote",False),("macro_reason","approved"),
                ("quote_reason","outside"),("inferred","arbitrary"),("extra",1),("macro",1)):
        rows=fixture()
        rows[1][k]=v
        refuse("bad "+k,json.dumps(rows).encode())
    rows=fixture()
    rows[0]["back"]=500000
    refuse("invented price",json.dumps(rows).encode())
    refuse("duplicate field",json.dumps(fixture()).encode().replace(b'"i": 0',b'"i": 0,"i": 0',1))
    print(json.dumps(dict(synthetic_passed=len(passed),observations=0)))


if __name__=="__main__":
    run()
