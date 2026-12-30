"""Synthetic schedules, prior-day conflicts, costs and withholding only."""
from pathlib import Path
from types import SimpleNamespace
import runpy
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from primary import D, CAP, R37, R39, put, opportunities, trace

r37=runpy.run_path(str(R37/"primary.py"))
r39=runpy.run_path(str(R39/"primary.py"))
r31,_,r27=r37["utilities"]()
Audit = sys.modules["pricing"].Audit
H=3600
calendar=[dict(decision=r31["stamp"](t),kucoin="BTC",binance="")
          for t in range(r31["START"]["full"],r31["END"],6*H)]
grid=r37["schedules"](r31,calendar)
assert len(grid["kucoin"])==1948 and all(not s for s in grid["binance"].values())
for bad in (calendar[1:], calendar+[calendar[-1]], [dict(calendar[0],kucoin="bogus")]+calendar[1:]):
    try:
        r37["schedules"](r31,bad)
    except (AssertionError,ValueError):
        continue
    raise AssertionError("invalid schedule")
print("PASS separate feed calendars, six-hour clock, duplicate and missing rows, unlisted symbol")


class Absent(Exception):
    def __init__(self,t,why,debit):
        self.t,self.what,self.debit=t,why,debit


def synthetic(market,rule,lot,cash,cache):
    assert market[lot[3]]=="fixture"
    cap=v.terms(cash)
    key=lot if cap==CAP else lot+(cap,)
    assert key not in cache
    if lot[1]==200:
        raise Absent(int(lot[2])+H,"price_gap",D(".55"))
    cache[key]=("close",None,"shared_day")
    return "close",None,"computed"


v=SimpleNamespace(terms=lambda cash:min(CAP,cash/10),epoch=int,iso=str,
                  FEE=D(".001"),STOP=D(".85"),bounds=lambda *args:None,ticked=lambda p,*args:p)
c=SimpleNamespace(v=v,H=H,DAY=24*H,U=108*H,TIMES={"full":0,"restart":12*H},
                  SOURCES2=["test"],TERMS=(0,200),TICKET=CAP,Absent=Absent,
                  SOLD=r31["LOT_FIELDS"],initial=synthetic,integrity=lambda *args:None)
days=r27["Days"](c,{"A":SimpleNamespace(step=D(".01"),tick=D(".01"))})
for x in range(0,84,12):
    q=D(".61")
    debit=q*D("1.001")
    credit=q*D(".5")*D(".999")
    rec=str((x+1)*H),str((x+6)*H),"stop",q,D(1),D(".5"),debit,credit,credit-debit,-q/2
    lot="test",0,str(x*H),"A"
    assert put(c,r39,days,lot,CAP,"ok",rec,"round39")
    assert not put(c,r39,days,lot,CAP,"ok",rec,"main")
try:
    put(c,r39,days,lot,CAP,"close",None,"quantity_hold")
except AssertionError:
    pass
else:
    raise AssertionError("conflicting prior accepted")
assert put(c,r39,days,lot,D(".55"),"open",None,"affordable")
assert days.cache[lot][0]=="ok" and days.cache[lot+(D(".55"),)][0]=="open"
clock={d:"A" for d in range(0,c.U,6*H)}
wanted=opportunities(c,{"test":clock})
assert len(wanted)==28 and ("test",0,str(84*H),"A") not in wanted
assert opportunities(c,{"test":{83*H:"A",82*H:""}})==set()
print("PASS checked prior identities, exact cap, conflict rejection, no quote at the horizon")

audit=Audit(c,days,frozenset(days.cache),{})
loaded=[]
book=r37["LazyBook"]("test",lambda feed:loaded.append(feed) or {"A":"fixture"})
row,trades,reviews,issue=r37["account"](c,r27,("full","test",0),clock,(D(8),D(9)),audit,book)
assert not issue and len(trades)==6 and loaded==["test"]
assert reviews[1]["status"]=="busy" and reviews[-1]["status"]=="late"
assert len(days.new)==2 and all(item["cap"]<CAP for item in days.new)
assert audit.log[6]["stock_prior"]==0 and audit.log[6]["calculated"]==1
assert row["cash"]==8+sum(r["net"] for r in trades)
assert row["no_asset"]==row["cash"] and row["top"]==""
assert row["passive"]==9 and row["control"]==8
status=audit.lookup(dict(window="full",feed="test",micro=0,decision=str(72*H),symbol="A"),row["cash"],book)
assert status==("close",None,"shared_day") and audit.log[-1]["repeated"]==1
assert len(days.new)==2
other,_,_,gap=r37["account"](c,r27,("restart","test",200),clock,(8,8),audit,book)
assert gap and other["cash"]=="" and other["outstanding_debit"]==D(".55")
assert other["remaining_cash"]==D("7.45") and gap["decision"]==str(12*H)
assert len(loaded)==1
r37["verify_account_prices"](c,audit)
coverage=trace(audit,wanted-audit.previous,r39["key"])
assert coverage["smaller_priced"]==2 and coverage["full_cap_priced"]==1
print("PASS sale-hour exclusion, declining cap, refusal reuse, fee separation, restart, unresolved debit")

from primary import check_gaps

key=r39["key"]
stock={("test",0,"0","A"):("close",None,"round41"),
       ("test",200,"0","A",D(".55")):("close",None,"prior")}
needed={("test",m,"0","A") for m in (0,200)}
gap=dict(feed="test",micro="200",decision="0",symbol="A",cap="0.62")
assert check_gaps([gap],key,stock,needed)=={("test",200,"0","A")}
for invalid in ([],[gap,gap],[dict(gap,micro="0")],[dict(gap,cap=".55")],[dict(gap,symbol="B")]):
    try:
        check_gaps(invalid,key,stock,needed)
    except AssertionError:
        continue
    raise AssertionError("incorrect cache inventory accepted")
print("PASS exact prior fee and cap, partial-size key, rejected stale, duplicate and absent inventory")

from primary import add_checked
example=r27["Days"](c,{"A":SimpleNamespace(step=D(".01"),tick=D(".01"))})
sale=dict(window="full",feed="test",micro=0,decision=lot[2],symbol="A",cap="0.62",status="ok",
          **dict(zip(c.SOLD,rec,strict=True)))
refusal=dict(sale,micro=200,status="close",**dict.fromkeys(c.SOLD,""))
c.norm=lambda r:tuple(r[k] for k in c.SOLD)
assert add_checked(c,r39,example,[sale,refusal],"round47")==2
assert example.cache[lot]==("ok",rec,"round47")
assert example.cache[("test",200,lot[2],"A")]==("close",None,"round47")
for r in (sale,dict(refusal,decision="0",debit="0"),dict(refusal,decision="0",status="missing"),
          dict(refusal,decision="0",cap="0.6199"),dict(sale,decision="0")):
    try:
        add_checked(c,r39,example,[r],"round47")
    except AssertionError:
        continue
    raise AssertionError("accepted inconsistent prior term")
assert len(example.cache)==2
print("PASS prior sale and refusal, duplicated key, nonblank refusal, missing term, mismatched cap and appointment")

# Refusals carry no fill time. Their archived source must also be a D+1 source.
newdays=r27["Days"](c,example.rules)
delayed=dict(sale,entry=str(int(lot[2])+2*H))
for row,source in ((delayed,"round49"),(sale,"round51"),(refusal,"round51"),
                   (dict(sale,exit=str(int(lot[2])+26*H),reason="time"),"round49")):
    try:
        add_checked(c,r39,newdays,[row],source)
    except AssertionError:
        continue
    raise AssertionError("accepted mismatched execution or prior source")
assert not newdays.cache
assert add_checked(c,r39,newdays,[sale,refusal],"round49")==2
assert newdays.cache[lot]==("ok",rec,"round49")
print("PASS R49 exact daily terms, rejected delayed appointments, horizon changes and delayed refusal source")

# Reuse R55 checked D+1 daily sales and refusals with no access to a price tape.
daily=r27["Days"](c,example.rules)
timed=dict(sale,exit=str(int(lot[2])+25*H),reason="time")
at_open=dict(refusal,status="open")
for row in (delayed,dict(timed,reason="stop"),dict(sale,reason="time"),
            dict(at_open,cap=".61"),dict(at_open,entry=timed["entry"])):
    try:
        add_checked(c,r39,daily,[row],"round55")
    except AssertionError:
        continue
    raise AssertionError("accepted invalid R55 term")
assert not daily.cache
assert add_checked(c,r39,daily,[timed,at_open],"round55")==2
replay=Audit(c,daily,frozenset(daily.cache),{})
def unexpected_source(feed):
    raise AssertionError("unexpected fresh pricing")
no_tape=r37["LazyBook"]("test",unexpected_source)
for window in ("full","restart"):
    for micro in (0,200):
        req=dict(window=window,feed="test",micro=micro,decision=lot[2],symbol="A")
        result=replay.lookup(req,D("6.20"),no_tape)
        assert result==(("ok",c.norm(timed),"round55") if micro==0 else ("open",None,"round55"))
        assert replay.log[-1]["stock_prior"] and not replay.log[-1]["calculated"]
        assert replay.log[-1]["repeated"]==int(window=="restart")
assert not daily.new and no_tape.book is None
r37["verify_account_prices"](c,replay)
print("PASS R55 exact daily time sale, opening refusal, shared restart and fee isolation without pricing")
