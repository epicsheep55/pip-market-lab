"""Invented records only. Check delayed settlement, repeated fees and occupancy."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from primary import D, H, stamp, evaluate, loaders, account, Unpriced

RULE = dict(tick=".0001",minimum=".01",maximum="100",step=".01",quote_min=".1",
            quote_max="100",min_funds=".1",quote_step=".001")
c = loaders()
c.update(START={"full":0}, END=48*H)
key = ("full","kucoin",0)


def daily(d=0, end=25, low=False, cost=0):
    fixed = D(cost)/1_000_000
    raw = D(".4") if low else D(".51")
    sell = D(".3996") if low else D(".5094")
    debit,credit = D(".4999995")+fixed,sell*D(".999")-fixed
    return dict(status="ok",origin="new",entry=stamp(d+H),exit=stamp(d+end*H),
                reason="stop" if low else "time",units="1",buy=".4995",sell=sell,
                debit=debit,credit=credit,net=credit-debit,gross=raw-D(".499"))


def tape(d=0,close=".5"):
    hours = {d+i*H:dict(open=".499",low=".49",close=".5") for i in range(1,8)}
    hours[d+6*H]["close"]=close
    hours[d+8*H]=dict(open=".51")
    return hours


tie, check = evaluate(0,daily(),RULE,tape(close=".5011"),0)
assert check["status"]=="keep" and check["estimate"]==tie["debit"]
extra, check = evaluate(0,daily(cost=200),RULE,tape(close=".5011"),200)
assert check["status"]=="request" and extra["reason"]=="early" and extra["gross"]==D(".011")
for h, state in ((6,"stopped"),(7,"request")):
    bars = tape()
    bars[h*H]=dict(open=".4",low=".39")
    sale, check = evaluate(0,daily(end=h,low=True),RULE,bars,0)
    assert sale["reason"]=="stop" and check["status"]==state
    assert (check["estimate"]=="")== (h==6)
bars = tape()
bars[8*H].update(low=".1",close=".2")
assert evaluate(0,daily(),RULE,bars,0)[0]["sell"]==D(".5094")
quotes = {("kucoin",0,0,"BTC"):daily(),("kucoin",0,12*H,"BTC"):daily(d=12*H)}
book = {("kucoin","BTC"):tape() | tape(12*H)}
picks = [(d*H,dict(kucoin="BTC" if d in (0,6,12) else "")) for d in range(0,48,6)]
def simulate(cache):
    return account(c,key,picks,(D(8),D(8)),quotes,book,{"BTC":RULE},cache)
cache = {}
acct,sales,review,assess,problem = simulate(cache)
assert not problem and len(sales)==len(assess)==len(cache)==2
assert [r["status"] for r in review[:3]]==["bought","busy","bought"]
assert acct["cash"]==D(8)+sum(x["net"] for x in sales)
assert simulate(cache)[0]==acct and len(cache)==2
del book["kucoin","BTC"][7*H]["close"]
withheld = simulate({})
assert withheld[0]["cash"]=="" and withheld[0]["unresolved"]==1
assert withheld[0]["remaining_cash"]==8-D(".4999995")
assert withheld[0]["outstanding_debit"]==D(".4999995")
print("PASS: break-even, fee, D+6 and D+7 stops, D+8 opening, next funded slot, reuse and unresolved marks")
