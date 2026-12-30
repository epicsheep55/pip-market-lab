"""Anonymous, invented paired-visit fixtures. No access to any visit file."""
from copy import deepcopy
from pathlib import Path
import runpy

api=runpy.run_path(str(Path(__file__).with_name("verify.py")))
api["prior"]["load"]()
review=api["review"]
def q(start,amount,expected=1_000_000):
    return dict(input=amount,expected=expected,minimum=(expected*9926+9999)//10000,
                start_ms=start,end_ms=start+100,requested_bps=74,impact="1",field="points",
                response_date_ok=True,amounts_ok=True,direction_ok=True,router_ok=True,slippage_ok=True,
                path_ok=True,ok=True,reason="ok",issues=[])

def row(i,age,market):
    return dict(i=i,market=market*64,age_ms=age,migration_ms=age,sale_ms=age,flow_ms=age,
                verified=True,migration=True,rug=True,macro=False,veto=True,recent=True,duplicate=False,
                eligible=age<=60000,size=165,base="USDC",tier_bps=1000)

def example(i=1):
    start=api["START"][i]
    rows=[row(0,120000,"a"),row(1,60000,"b"),row(2,30000,"c")]
    if i==2: rows[1].update(eligible=False,duplicate=True)
    buy=q(1,707311)
    sale=q(2701,buy["minimum"],700000)
    v=dict(visit=i,program=api["SOURCE"],plan=api["PLAN"],earlier="e"*64 if i==2 else None,
           started_ms=start,decision_ms=start,elapsed_ms=2801,scope="public_only",coverage=True,
           disarmed=True,stopped=False,verified_trades=0,live_authority=False,selected=i,
           principal=707311,rows=rows,buy=buy,sale=sale,reason="indicative_pair")
    v["attempt"]=api["attempt_sha"](v)
    return v

r=review(example(),1)
assert r["no_bridge_and_new_bridge"]==("at_or_above","at_or_above") and r["veto"] and not r["macro"]
assert review(example(2),2,"e"*64,"b"*64)["selected"]==2
v=example()
v["sale"]=q(2701,v["buy"]["minimum"],685000)
assert review(v,1)["no_bridge_and_new_bridge"]==("at_or_above","below")
v=example()
v["buy"].update(impact="-1.0000000000000000000000001",ok=False,reason="over_limit",issues=["over_limit"])
v.update(sale=None,reason="buy_unavailable")
assert review(v,1)["no_bridge_and_new_bridge"]==("missing","missing")
v=example()
v.update(sale=None,buy=dict(start_ms=10,end_ms=20,input=707311,ok=False,reason="http_429"),
         stopped=True,reason="buy_unavailable")
assert review(v,1)["stopped"]
v=example()
for r in v["rows"]:r.update(eligible=False,migration=False)
v.update(buy=None,sale=None,reason="no_fresh_market",selected=None,principal=None)
assert review(v,1)["eligible"]==0
v=example()
v["rows"][1]["sale_ms"]=120000
v.update(buy=None,sale=None,reason="sale_evidence_expired")
assert not review(v,1)["complete"]
v=example()
v["rows"][1]["sale_ms"]=119000
v.update(reason="expired")
assert not review(v,1)["complete"]
v=example()
v.update(disarmed=False,stopped=True,reason="read_or_guard_failure")
assert not review(v,1)["checkable"]
mutations=[
    ("live_authority",True),("verified_trades",False),("coverage",False),("plan","0"*64),
    ("started_ms",api["START"][1]+60000),("attempt","f"*64),("program","f"*64),
    ("principal",707310),("selected",True),("selected",2),("rows.1.recent",False),
    ("rows.1.rug",False),("rows.1.veto",False),("rows.1.migration_ms",60001),
    ("rows.1.sale_ms",120001),("rows.1.flow_ms",60001),("rows.1.duplicate",True),
    ("rows.1.size",170),("rows.1.base","other"),("rows.1.tier_bps",750),
    ("buy.input",707312),("buy.expected",True),("buy.minimum",992601),
    ("buy.impact",None),("buy.impact","1.0000000000000000000001"),("buy.response_date_ok",False),
    ("buy.path_ok",False),("buy.ok",False),("buy.router_ok",False),("sale.start_ms",2700),
    ("sale.input",1000000),("sale.input",992601),("sale.requested_bps",75),
    ("sale.impact","-1.00000001"),("sale",None),("elapsed_ms",12001),("stopped",True)]
for pointer,value in mutations:
    v=example()
    field=v
    keys=pointer.split(".")
    for k in keys[:-1]:
        field=field[int(k) if k.isdigit() else k]
    field[keys[-1]]=value
    if pointer=="started_ms":
        v.update(decision_ms=value,attempt=api["attempt_sha"](v))
    try:
        review(v,1)
    except ValueError:
        continue
    raise AssertionError(pointer)
print("9 expected outcomes and",len(mutations),"rejected projection changes")
