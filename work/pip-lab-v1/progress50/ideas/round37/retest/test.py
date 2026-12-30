"""Invented schedules and daily terms only. No market files are opened."""
from pathlib import Path
from types import SimpleNamespace
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from primary import D, account, schedules, utilities
from pricing import Audit, LazyBook, verify_account_prices


r31,r29,r27=utilities()
H=3600
records=[dict(decision=r31["stamp"](d),kucoin="BTC",binance="ETH")
         for d in range(r31["START"]["full"],r31["END"],6*H)]
picked=schedules(r31,records)
assert len(picked["kucoin"])==1948 and picked["binance"][r31["START"]["restart"]]=="ETH"
assert picked["kucoin"][r31["START"]["restart"]]=="BTC"
for bad in (records[1:],records+[records[-1]], [dict(records[0],kucoin="fake")]+records[1:]):
    try:
        schedules(r31,bad)
    except (AssertionError,ValueError):
        continue
    raise AssertionError("invalid schedule accepted")


class Absent(Exception):
    def __init__(self,t,why,debit):
        self.t,self.what,self.debit=t,why,debit


def missing(market,rule,lot,cash,cache):
    assert market[lot[3]]=="fixture"
    key=lot if cash>=D("6.20") else lot+(cash/10,)
    assert key not in cache
    if lot[1]==200:
        raise Absent(int(lot[2])+H,"price_gap",D(".55"))
    cache[key]=("close",None,"shared_day")
    return "close",None,"computed"


v=SimpleNamespace(terms=lambda cash:min(D(".62"),cash/10),epoch=int,iso=str,
                  FEE=D(".001"),STOP=D(".85"),bounds=lambda *args:None,ticked=lambda p,*args:p)
c=SimpleNamespace(v=v,H=H,DAY=24*H,U=108*H,TIMES={"full":0,"restart":12*H},
                  TICKET=D(".62"),Absent=Absent,SOLD=r31["LOT_FIELDS"],initial=missing,integrity=lambda *args:None)
days=r27["Days"](c,{"A":SimpleNamespace(step=D(".01"),tick=D(".01"))})
for x in range(0,84,12):
    q=D(".61")
    debit=q*D("1.001")
    credit=q*D(".5")*D(".999")
    rec=str((x+1)*H),str((x+6)*H),"stop",q,D(1),D(".5"),debit,credit,credit-debit,-q/2
    days.cache["test",0,str(x*H),"A"]=("ok",rec,"daily")
audit=Audit(c,days,frozenset(days.cache),{})
loaded=[]
book=LazyBook("test",lambda feed:loaded.append(feed) or {"A":"fixture"})
clock={d:"A" for d in range(0,c.U,6*H)}
row,trades,reviews,issue=account(c,r27,("full","test",0),clock,(8,8),audit,book)
assert not issue and len(trades)==6 and loaded==["test"]
assert reviews[1]["status"]=="busy" and reviews[-1]["status"]=="late"
assert len(days.new)==2 and all(item["cap"]<D(".62") for item in days.new)
assert audit.log[6]["stock_prior"]==0 and audit.log[6]["calculated"]==1
assert row["cash"]==8+sum(r["net"] for r in trades)
assert row["no_asset"]==row["cash"] and row["top"]==""
assert row["passive"]==row["control"]==8
verify_account_prices(c,audit)
status=audit.lookup(dict(window="full",feed="test",micro=0,decision=str(72*H),symbol="A"),row["cash"],book)
assert status==("close",None,"shared_day") and audit.log[-1]["repeated"]==1
assert len(days.new)==2
other,_,_,gap=account(c,r27,("restart","test",200),clock,(8,8),audit,book)
assert gap and other["cash"]=="" and other["outstanding_debit"]==D(".55")
assert other["remaining_cash"]==D("7.45") and gap["decision"]==str(12*H)
assert len(loaded)==1
verify_account_prices(c,audit)
print("PASS: two feeds, strict dates, sale-hour exclusion, reduced cap, refusal reuse, fee separation, restart, unresolved debit")
