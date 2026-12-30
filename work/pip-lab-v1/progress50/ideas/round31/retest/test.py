"""Invented appointments only. Exercise the cash clock independently of selection."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from primary import D, H, LOT_FIELDS, funded, original_fields, stamp, validate


def row(at, exit_at, fee=0, q=".5", sell="1.10", origin="new"):
    x = D(fee)/1000000
    debit = D(q)*D("1.001")+x
    credit = D(sell)*D(q)*D(".999")-x
    r = dict(status="ok",entry=stamp((at+1)*H),exit=stamp(exit_at*H),
             reason="time" if exit_at==at+25 else "stop",units=q,buy="1",sell=sell,
             debit=str(debit),credit=str(credit),net=str(credit-debit),
             gross=str(D(q)*(D(sell)-1)),origin=origin)
    validate(r,at*H,fee)
    return r


def case(times, quotes, fee=0, end=60, window="full"):
    cal = [(t*H,dict(kucoin=s,binance="")) for t,s in times]
    book = {("kucoin",fee,t*H,s):r for t,s,r in quotes}
    return funded((window,"kucoin",fee),cal,(D(8),D(8)),book,end*H)


seq = [(0,"BTC"),(6,"BTC"),(12,"SOL"),(18,""),(24,"ETH"),(42,"ETH")]
base = [(0,"BTC",row(0,6,sell=".85")),(12,"SOL",row(12,37,origin="daily"))]
account, sales, reviews, issue = case(seq,base)
assert not issue and [x["status"] for x in reviews] == ["bought","busy","bought","blank","busy","late"]
assert [x["used"] for x in reviews] == ["new","","daily","","",""]
assert account["cash"] == 8 + sum(x["net"] for x in sales) and account["sales"]==2
assert account["top"]=="SOL" and account["stops"]==1
assert sales[0]["settled"]==D(8)+sales[0]["net"]
original = base[0][2] | {"units":".5000","buy":"1.000","sell":"0.8500"}
copied = original_fields(sales[0],{("kucoin",0,0,"BTC"):original})
assert all(copied[k]==original[k] for k in LOT_FIELDS)
assert copied["settled"]==sales[0]["settled"]
different = [(0,"BTC",row(0,6,200,".49",".85"))]
assert case([(0,"BTC")],different,200)[1][0]["units"]==D(".49")
for state in ("close","open"):
    rejected = dict.fromkeys(LOT_FIELDS,"")
    rejected.update(status=state,origin="new")
    validate(rejected,0,200)
    alt = case([(0,"BTC")],[(0,"BTC",rejected)],200)
    assert alt[0]["cash"]==8 and alt[0]["refused_"+state]==1 and not alt[1]
assert case([(0,"")],[],window="restart")[0]["cash"]==8
assert case([(0,"BTC")],[],end=25)[2][0]["status"]=="late"
assert case([(0,"BTC")],[])[0]["problem"]=="absent_price"
unsettled = case([(0,"BTC")],[(0,"BTC",row(0,25) | {"exit":stamp(60*H)})])
assert unsettled[0]["unresolved"]==1 and unsettled[0]["cash"]==""
assert unsettled[0]["remaining_cash"]==D(8)-unsettled[0]["outstanding_debit"]
losses = [(t,"BTC",row(t,t+1,q=".6",sell=".70")) for t in range(0,72,6)]
lower = case([(t,s) for t,s,r in losses],losses,end=108)
assert lower[0]["problem"]=="lower_cap" and lower[0]["cash"]=="" and lower[3]["cap"]<D(".62")
ties = [(0,"SOL",row(0,25)),(30,"BTC",row(30,55))]
assert case([(0,"SOL"),(30,"BTC")],ties)[0]["top"]=="BTC"
print("PASS: sale-hour exclusion, blank/busy/late, fee-specific units and refusals, origin, reset, missing sale, lower cap and ties")
