"""Only invented orders, bars, calendars and accounts. No archive access."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from primary import H,D,stamp,CAP,Prices,Unpriced,evaluate,eligible,account,coverage,market

rule=dict(minimum="1",maximum="10",step="1",tick=".0001",quote_min=".1",quote_max="10",min_funds=".1")


def bar(x=".4990"):
    return dict(open=x,low=x,close=x)


bars={i*H:bar() for i in (-1,*range(1,74))}
bars[73*H]=dict(open=".55",low=".10",close=".25")
assert not eligible(0,73*H) and eligible(0,73*H+1)
assert set(bars)==coverage({"x":{0:"A",H:"B",3*H:""}},74*H)["x","A"]
grid={("x","A"):set(bars)}
rows=[dict(feed="x",symbol="A",hour=stamp(t),**r) for t,r in bars.items()]
assert set(market(rows,grid)["x","A"])==set(bars)
for bad in (rows[:-1],rows+[rows[0]],rows+[dict(rows[0],hour=stamp(0))],
            [dict(rows[0],low="NaN")]+rows[1:],[dict(rows[0],low="9")]+rows[1:]):
    try:
        market(bad,grid)
    except (Unpriced,AssertionError):
        continue
    raise AssertionError("bad archive accepted")
print("PASS strict end and exact coverage, invalid, missing, duplicate and unexpected hours")

for m in (0,200):
    fee=D(m)/1000000
    ok,sale=evaluate(0,CAP,rule,bars,m)
    assert ok=="ok" and sale["entry"]==stamp(H)
    assert sale["reason"]=="time" and sale["exit"]==stamp(73*H)
    assert sale["debit"]==D(".4999995")+fee and sale["sell"]==D(".5494")
    assert sale["credit"]==D(".5494")*D(".999")-fee
    assert sale["gross"]==D(".051") and sale["net"]==sale["credit"]-sale["debit"]
    assert evaluate(0,CAP,rule,bars|{0:bar("0"),74*H:bar("0")},m)==(ok,sale)
    assert evaluate(0,CAP,rule,{-H:bar(".70")},m)==("close",None)
    assert evaluate(0,CAP,rule,bars|{H:bar(".70")},m)==("open",None)
    assert evaluate(0,sale["debit"]-D(".00000001"),rule,bars,m)==("close",None)
    for h in range(1,73):
        tape=bars|{h*H:dict(bar(),low=".424575")}
        sold=evaluate(0,CAP,rule,tape,m)[1]
        assert sold["reason"]=="stop" and sold["exit"]==stamp(h*H)
        assert sold["sell"]==D(".4241")
    gap=evaluate(0,CAP,rule,bars|{3*H:bar(".40")},m)[1]
    assert gap["reason"]=="stop" and gap["sell"]==D(".3996")
    for missing in (-1,*range(1,74)):
        try:
            evaluate(0,CAP,rule,{t:r for t,r in bars.items() if t!=missing*H},m)
        except Unpriced as error:
            assert error.debit==(D(0) if missing<=1 else sale["debit"])
            continue
        raise AssertionError("missing price accepted")
print("PASS both charges, D-1 and D+1 only, D+1 to D+72 stops, D+73 opening priority and withheld debits")

clock={d:"A" for d in range(0,96*H,6*H)}
clock[18*H]=""
tape={i*H:bar() for i in range(-1,97)}
tape[6*H]=bar(".40")
prices=Prices({("x","A"):tape},{"A":rule})
for window in ("full","restart"):
    a,sales,reviews,issue=account(0,96*H,(window,"x",0),clock,(D(9),D(7)),prices)
    assert not issue and len(sales)==2
    assert [r["status"] for r in reviews]==["bought","busy","bought","blank"]+["busy"]*11+["late"]
    assert a["cash"]==8+sum(r["net"] for r in sales)
    assert a["passive"]==7 and a["control"]==9
assert len(prices.new)==2 and len(prices.log)==4
assert all(r["used"]=="shared_day" for r in prices.log[2:])
assert prices.lookup(dict(feed="x",symbol="A",micro=200,decision=stamp(0)),0,CAP)[2]=="computed"
assert prices.lookup(dict(feed="x",symbol="A",micro=0,decision=stamp(0)),0,D(".48"))[:2]==("close",None)
assert len(prices.new)==4
bad=Prices({("x","A"):{t:v for t,v in tape.items() if t!=84*H}},{"A":rule})
a,sales,reviews,issue=account(0,96*H,("full","x",0),clock,(D(8),D(8)),bad)
assert issue and a["cash"]=="" and len(sales)==1 and a["outstanding_debit"]==D(".4999995")
assert a["remaining_cash"]==sales[0]["settled"]-a["outstanding_debit"]
print("PASS occupied through sale, blank precedence, reset, fee and cap separation, shared appointments and withheld cash")

for m in (0,200):
    ok,normal=evaluate(0,CAP,rule,bars,m)
    assert ok=="ok"
    assert evaluate(0,CAP,rule,bars|{73*H:dict(open=".55")},m)==(ok,normal)
    # Prior and opening references independently size quantities from their own prices.
    small=dict(rule,minimum=".1",step=".1")
    pos=evaluate(0,CAP,small,bars|{-H:bar(".20")},m)[1]
    assert pos["units"]==D("1.2") and pos["buy"]==D(".4995")
    for h in (1,24,25,48,49,72):
        for key in ("low","close"):
            damaged=bars|{h*H:{k:v for k,v in bar().items() if k!=key}}
            try:
                evaluate(0,CAP,rule,damaged,m)
            except Unpriced as error:
                assert error.debit==normal["debit"]
            else:
                raise AssertionError("missing held mark")
        short={t:r for t,r in bars.items() if t<h*H}
        short[h*H]=dict(open=".4990" if h==1 else ".40",low=".40")
        hit=evaluate(0,CAP,rule,short,m)[1]
        assert hit["exit"]==stamp(h*H) and hit["reason"]=="stop"
        assert hit["sell"]==D(".4241" if h==1 else ".3996")
    for patch in ({73*H:bar(".05")},{48*H:dict(bar(),close=".05")},
                  {72*H:dict(low=".41",close=".49")}):
        try:
            evaluate(0,CAP,rule,bars|patch,m)
        except Unpriced as error:
            assert error.debit==normal["debit"]
        else:
            raise AssertionError("invalid mark or missing stop opening")
print("PASS actual size at opening, stop before mark, held-hour validation, unresolved low or sale")

# A predictable early stop cannot rescue a nomination lacking its entire horizon.
empty=Prices({},{"A":rule})
for end in (72*H,73*H):
    a,s,r,e=account(0,end,("full","x",0),clock,(D(9),D(7)),empty)
    assert not e and not s and not empty.log and a["cash"]==8
    assert {x["status"] for x in r}=={"late","blank"}
# A fully valid appointment at the exact next second can use a D+73 opening.
only={d:("A" if d==0 else "") for d in clock}
one=Prices({("x","A"):bars},{"A":rule})
a,s,r,e=account(0,73*H+1,("full","x",0),only,(D(9),D(7)),one)
assert not e and len(s)==1 and s[0]["exit"]==stamp(73*H)
assert a["cash"]==D(8)+s[0]["net"]==a["remaining_cash"]
for broken,owed in (({-H:bar()},D(0)),(bars|{73*H:{}},D(".4999995"))):
    check=Prices({("x","A"):broken},{"A":rule})
    for window in ("full","restart"):
        a,s,r,e=account(0,96*H,(window,"x",0),only,(D(9),D(7)),check)
        assert e and not s and len(r)==1 and a["cash"]==""
        assert r[0]["status"]==("unresolved" if owed else "missing")
        assert e["debit"]==owed==a["outstanding_debit"] and a["remaining_cash"]==8-owed
    assert len(check.new)==1 and check.log[-1]["repeated"]==1
print("PASS strict D+73 boundary, withheld outcomes, missing vs outstanding debit and repeated failure")
