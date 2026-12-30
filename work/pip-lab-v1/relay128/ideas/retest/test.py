"""Synthetic schedule, immutable duration, exact dates and cash. No source records."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from primary import (D,H,stamp,eligible,coverage,market,Prices,Unpriced,account,
                     evaluate,duration,decisions,CAP,appointment)

rule=dict(minimum="1",maximum="10",step="1",tick=".0001",
          quote_min=".1",quote_max="10",min_funds=".1")


def bar(raw=".4990"):
    return dict(open=raw,low=raw,close=raw)


def rejected(fn,*args):
    try:
        fn(*args)
    except (AssertionError,ValueError):
        return
    raise AssertionError("accepted invalid case")


assert [duration("A",n) for n in range(4,8)]==[24,24,24,72]
assert all(duration("",n)==0 for n in range(8))
for n in (-1,0,3,8,True,7.0,"7"):
    rejected(duration,"A",n)
for value in (("A",0),("A",48),("A",24.0),("",24),("",False)):
    rejected(appointment,value)
c={"FEEDS":("x","y"),"NAMES":("A","B")}
ticks=range(0,18*H,6*H)
choices=[dict(decision=stamp(t),x=x,y=y) for t,x,y in zip(ticks,("A","","B"),("B","A",""))]
rows=[]
for f,counts in (("x",[6,7,7]),("y",[7,4,1])):
    for r,n in zip(choices,counts):
        rows.append(dict(feed=f,decision=r["decision"],symbol=r[f],rising=str(n),
                         hours=str(duration(r[f],n) or "")))
cal=decisions(c,ticks,choices,rows)
assert list(cal["x"].values())==[("A",24),("",0),("B",72)]
assert list(cal["y"].values())==[("B",72),("A",24),("",0)]
for patch in (dict(hours="72"),dict(hours="48"),dict(symbol="B"),dict(rising="7"),
              dict(rising="3"),dict(rising="06"),dict(feed="y"),dict(decision=stamp(H))):
    rejected(decisions,c,ticks,choices,[dict(rows[0],**patch),*rows[1:]])
rejected(decisions,c,ticks,choices,rows[:-1])
rejected(decisions,c,ticks,choices,rows+[rows[0]])
rejected(decisions,c,ticks,choices,[rows[0],dict(rows[1],hours="24"),*rows[2:]])
rejected(decisions,c,ticks,choices,[dict(rows[0],hours="72",rising="7"),*rows[1:]])
print("PASS feed order, original symbol, blank, strict unanimity, constant and corrupted schedule rejection")

for hold in (24,72):
    expire=(1+hold)*H
    bars={i*H:bar() for i in (-1,*range(1,hold+2))}
    bars[expire]=dict(open=".55",low=".01",close=".10")
    assert not eligible(0,expire,hold) and eligible(0,expire+1,hold)
    seq={0:("A",hold),H:("B",hold),2*H:("",0)}
    grid=coverage({"x":seq},expire+1)
    assert grid=={("x","A"):set(bars)}
    tape=[dict(feed="x",symbol="A",hour=stamp(t),**r) for t,r in bars.items()]
    assert set(market(tape,grid)["x","A"])==set(bars)
    for bad in (tape[:-1],tape+[tape[0]],tape+[dict(tape[0],hour=stamp(0))],
                [dict(tape[0],low="NaN")]+tape[1:],[dict(tape[0],low="9")]+tape[1:]):
        rejected(market,bad,grid)
    for micro in (0,200):
        fee=D(micro)/1000000
        def order(hours):
            return evaluate(0,CAP,rule,hours,micro,hold)
        ok,sale=order(bars)
        assert ok=="ok" and sale["entry"]==stamp(H)
        assert sale["reason"]=="time" and sale["exit"]==stamp(expire)
        assert sale["debit"]==D(".4999995")+fee and sale["sell"]==D(".5494")
        assert sale["credit"]==D(".5494")*D(".999")-fee
        assert sale["gross"]==D(".051") and sale["net"]==sale["credit"]-sale["debit"]
        assert order(bars|{0:bar("0"),expire+H:bar("0"),expire:{"open":".55"}})==(ok,sale)
        assert order({-H:bar(".70")})==("close",None)
        assert order(bars|{H:bar(".70")})==("open",None)
        assert evaluate(0,sale["debit"]-D(".00000001"),rule,bars,micro,hold)==("close",None)
        for i in range(1,hold+1):
            hit=order(bars|{i*H:dict(open=".4990",low=".424575")})[1]
            assert hit["reason"]=="stop" and hit["exit"]==stamp(i*H) and hit["sell"]==D(".4241")
        assert order(bars|{2*H:bar(".40")})[1]["sell"]==D(".3996")
        for t in bars:
            try:
                order({k:r for k,r in bars.items() if k!=t})
            except Unpriced as err:
                assert err.debit==(0 if t<=H else sale["debit"])
                continue
            raise AssertionError("missing hour")
        for patch in ({H:dict(open=".4990")},{hold*H:dict(bar(),close=".05")},
                      {hold*H:dict(low=".41",close=".49")},{expire:bar(".05")}):
            try:
                order(bars|patch)
            except Unpriced as err:
                assert err.debit==sale["debit"]
            else:
                raise AssertionError("invalid surviving mark or sale")
    print("PASS",hold,"hours, exact horizon and coverage, both fees, all stops and missing hours")

book={i*H:bar() for i in range(-1,156)}
def prices(hours=book):
    return Prices({("x","A"):hours},{"A":rule})


def funded(seq,end,desk,window="full"):
    return account(0,end,(window,"x",0),seq,(D(9),D(7)),desk)


# Entry duration never changes as subsequent nominations switch the intended hold.
for initial,later in ((72,24),(24,72)):
    seq={t:("A",later) for t in range(0,108*H,6*H)}
    seq[0]=("A",initial)
    seq[6*H]=("",0)
    desk=prices()
    for window in ("full","restart"):
        a,s,r,e=funded(seq,108*H,desk,window)
        assert not e and len(s)==2 and s[0]["exit"]==stamp((1+initial)*H)
        assert s[1]["decision"]==stamp((initial+6)*H) and s[1]["exit"]==stamp(103*H)
        assert r[1]["status"]=="blank" and r[initial//6]["status"]=="busy"
        assert a["cash"]==8+sum(v["net"] for v in s)
        assert a["control"]==9 and a["passive"]==7
    assert all(r["used"]=="shared_day" for r in desk.log[len(desk.new):])
print("PASS fixed decision across switches, blank priority, settled cash and overlapping restart")

# Same apparent trade under different hypothetical schedules must not hit a stale cache.
desk=prices()
req=dict(window="full",feed="x",symbol="A",micro=0,decision=stamp(0))
for h in (24,72):
    status,sale,used=desk.lookup(req,0,CAP,h)
    assert used=="computed" and status=="ok" and sale["exit"]==stamp((h+1)*H)
    assert desk.lookup(req,0,CAP,h)[2]=="shared_day"
assert desk.lookup(req,0,D(".48"),24)==("close",None,"computed")
assert desk.lookup(dict(req,micro=200),0,CAP,72)[2]=="computed"
assert len(desk.new)==4
seq={d:("A",72) for d in range(0,72*H,6*H)}
empty=prices({})
a,s,r,e=funded(seq,72*H,empty)
assert a["cash"]==8 and not e and not s and not empty.log
assert {v["status"] for v in r}=={"late"}
print("PASS cache separates fee, cap and duration, insufficient horizon cannot shorten a hold")

seq={d:("A",24) for d in range(0,60*H,6*H)}
seq[6*H]=("A",72)
hit=book|{6*H:bar(".40")}
desk=prices(hit)
a,s,r,e=funded(seq,60*H,desk)
assert not e and s[0]["exit"]==stamp(6*H) and s[1]["decision"]==stamp(12*H)
assert [x["status"] for x in r][:3]==["bought","busy","bought"]
for t,debit in ((11*H,D(0)),(37*H,D(".4999995"))):
    desk=prices({k:v for k,v in hit.items() if k!=t})
    for window in ("full","restart"):
        a,s,r,e=funded(seq,60*H,desk,window)
        assert e and a["cash"]=="" and len(s)==1
        assert a["outstanding_debit"]==debit and a["remaining_cash"]==s[0]["settled"]-debit
        assert r[-1]["status"]==("unresolved" if debit else "missing")
    assert len(desk.new)==2 and desk.log[-1]["repeated"]==1
print("PASS sale-hour occupation, prior settlement, missing versus unresolved, repeated failure")
