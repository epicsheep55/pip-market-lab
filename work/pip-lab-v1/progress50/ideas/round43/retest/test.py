"""Synthetic order, exit, renewal and account checks. No historical inputs."""
from collections import Counter
from datetime import datetime
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from primary import account
from renew import D,H,CAP,fit,evaluate,stamp,original,Unpriced

d=0
rule=dict(minimum="1",maximum="10",step="1",tick=".0001",quote_min=".1",quote_max="10",min_funds=".1")
hours={i*H:dict(open=D(".499"),low=D(".495"),close=D(".499")) for i in range(-1,90)}
hours[17*H]["close"]=D(".6000")
hours[19*H]["open"]=D(".6000")
hours[49*H].update(open=D(".5500"),low=D(".2000"))
for micro in (0,200):
    extra=D(micro)/1000000
    state,daily=original(d,"A",CAP,rule,hours,micro)
    assert state=="ok" and daily["debit"]==D(".4999995")+extra
    assert daily["buy"]==D(".4995") and daily["exit"]==stamp(25*H)
    free=D("6.012006")+10*extra
    assert fit(free/10,D(".6"),rule,micro)["debit"]==free/10
    assert fit(free/10-D(".00000001"),D(".6"),rule,micro) is None
    def check(status,hours=hours,end=60*H,fresh="A",cash=free,paid=daily,shadow=None):
        sale,row=evaluate(d,paid,rule,hours,micro,fresh,cash,end,shadow)
        assert row==dict(status=status,fresh=fresh,review=stamp(24*H),cap=min(CAP,cash/10))
        assert sale["net"]==sale["credit"]-sale["debit"]<=sale["gross"]
        assert sale["units"]==1 and sale["debit"]==paid["debit"]
        return sale
    sale=check("extended")
    assert sale["exit"]==stamp(49*H) and sale["reason"]=="time"
    assert sale["sell"]==D(".5494") and sale["gross"]==D(".051")
    assert check("late",end=49*H)["exit"]==stamp(25*H)
    assert check("different",fresh="")["exit"]==stamp(25*H)
    assert check("different",fresh="B")["exit"]==stamp(25*H)
    assert check("close",cash=free-D(".0000001"))["exit"]==stamp(25*H)
    assert check("open",hours=hours|{19*H:dict(hours[19*H],open=D(".7"))})["exit"]==stamp(25*H)
    assert check("open",cash=D(7),shadow="open")["exit"]==stamp(25*H)
    for h,expected in ((1,"stopped"),(23,"stopped"),(24,"extended"),(25,"extended"),(48,"extended")):
        bars=hours|{h*H:dict(hours[h*H],low=D(".424575"))}
        _,stop=original(d,"A",CAP,rule,bars,micro)
        sold=check(expected,hours=bars,paid=stop)
        assert sold["exit"]==stamp(h*H) and sold["reason"]=="stop"
        if h==25:
            assert check("different",hours=bars,paid=stop,fresh="")["reason"]=="time"
    gap=hours|{25*H:dict(open=D(".4"),low=D(".39"),close=D(".4"))}
    assert check("extended",hours=gap)["sell"]==D(".3996")
    for h,k in ((2,"low"),(7,"close"),(19,"open"),(48,"close"),(49,"open")):
        bars=hours|{h*H:{f:v for f,v in hours[h*H].items() if f!=k}}
        try:
            check("extended",hours=bars)
        except Unpriced:
            continue
        raise AssertionError("missing held evidence accepted")
print("PASS fee and rounding boundaries, shadow cap, horizon, stop priority, gap fills, missing marks")

def cache():
    return dict(first={},exits={},new=[],uses=Counter())


c=dict(START={"full":0},END=60*H,epoch=lambda t:int(datetime.fromisoformat(t).timestamp()))
key="full","x",0
grid=[(i*H,dict(x={0:"A",18:"A",24:"B",42:"A",48:"A"}.get(i,""))) for i in range(0,60,6)]
def replay(bars,repeat=True):
    _,first=original(0,"A",CAP,rule,bars,0)
    quotes={("x",0,0,"A"):dict(**first,status="ok",origin="fixture")}
    if repeat:
        quotes["x",0,18*H,"A"]=dict(status="ok",origin="fixture")
    plan=grid if repeat else [(t,dict(x=r["x"] if t<=18*H else "")) for t,r in grid]
    return account(c,key,plan,(D(8),D(8)),quotes,{("x","A"):bars},{"A":rule},cache(),{})


out,sold,review,renew,problem=replay(hours)
assert not problem and len(sold)==len(renew)==1 and renew[0]["status"]=="extended"
assert out["cash"]==D(8)+sold[0]["net"] and sold[0]["exit"]==stamp(49*H)
assert all(review[i]["status"]=="busy" for i in (3,4,7,8))
bars=hours|{23*H:dict(hours[23*H],low=D(".41"))}
out,sold,_,renew,problem=replay(bars,False)
assert not problem and len(sold)==1 and renew[0]["status"]=="stopped"
bars=hours|{47*H:dict(hours[47*H],close=D(0))}
out,sold,_,renew,problem=replay(bars)
assert problem and not sold and out["cash"]=="" and out["outstanding_debit"]==D(".4999995")
print("PASS D+18 busy nomination, D+24 ignored, no second purchase or renewal, D+23 stop without repeat, withheld debit")
