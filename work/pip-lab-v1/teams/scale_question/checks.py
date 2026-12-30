"""Synthetic controls for prices, budgets, returns, slippage and settlement dates."""
from tape import CASES,HOUR,Q,stamp,pre_fixed,ratio_for,check
from accounts import drawdown,monthly,no_room,removal,tolerance,proportions,pricing


def test():
    passed=[]
    def ok(label,condition):
        check(condition,label)
        passed.append(label)
    board={HOUR*i:(100.,95.) for i in range(1,26)}
    ok("decision is not a purchase",ratio_for({**board,0:(200.,50.)},0)==("time",25*HOUR,1.))
    ok("stop at equality",ratio_for({**board,HOUR:(100.,85.)},0)==("stop",HOUR,.85))
    ok("adverse opening",ratio_for({**board,3*HOUR:(78.,75.)},0)==("stop",3*HOUR,.78))
    ok("first stop",ratio_for({**board,3*HOUR:(88.,80.),4*HOUR:(30.,25.)},0)==("stop",3*HOUR,.85))
    ok("sale-hour low ignored",ratio_for({**board,25*HOUR:(106.,20.)},0)==("time",25*HOUR,1.06))
    for j in (1,2,25):
        ok("no price "+str(j),ratio_for({k:v for k,v in board.items() if k!=HOUR*j},0) is None)
    v=[dict(decision=i) for i in range(4)]
    ok("exact original 10% threshold",no_room(6262000,620000,820000,3100,v[:1],[0]) is None)
    ok("one unit short",no_room(6261999,620000,820000,3100,v[:1],[99000])["index"]==0)
    ok("cannot fund a purchase with later receipts",no_room(*CASES["small"],6200,v,[-610000,-550000,-616000,10000000])["index"]==3)
    ok("original absolute limit",no_room(40000*Q,3100*Q,820000,3100,v,[0]*4)["index"]==0)
    ok("enlarged absolute limit",no_room(*CASES["scaled"],3100,v,[0]*4) is None)
    ok("same absolute fees in dollars",pre_fixed(3100*Q,0,1.)-6200==pre_fixed(620000,0,1.)-6200)
    ok("repeated settlement loss",drawdown(10,[1,-4,2,-4])==6)
    names=["2025-08","2025-08","2025-09","2025-10"]
    ok("earliest positive tie",removal([4,4,0,1],names,"sale")== (0,4,(0,)))
    ok("group all sales in month",removal([4,4,6,0],names,"month")==("2025-08",8,(0,1)))
    ok("no winner to remove",removal([-1,-2,-2,-4],names,"month")== (None,0,()))
    ok("literal highest month can be a loss",removal([-1,-2,-2,-4],names,"literal")==("2025-09",-2,(2,)))
    a,b=map(stamp,("2025-08","2025-09"))
    events=[dict(symbol="BTCUSDT",entry=a+HOUR,sale=a+25*HOUR,reason="time"),
            dict(symbol="ETHUSDT",entry=b-HOUR,sale=b+23*HOUR,reason="time")]
    years,detail=monthly({},CASES["small"],events,[80000,80100],3100,["2025-08","2025-09"])
    ok("carry preserves open debit",years[0]["cash_end"]+623100==years[0]["end"] and years[1]["open_cost"]==0)
    ok("one percent strict inequality",detail[0]["equals_one"] and not detail[0]["above_one"])
    ok("monthly and initial targets differ",not detail[1]["above_one"] and detail[1]["above_fixed"])
    ok("sixth root at benchmark",proportions(101**6-100**6,100**6)["constant_monthly_pct"]=="1.000000000000")
    z=[1.,1.,1.,1.]
    checkq=tolerance({},"all",CASES["small"],0,0,v,z,names,.95)[0]
    ok("slippage zero profit never passes",checkq["cap_q"] is None and checkq["fail_q"]==0)
    ratios=[1.0003,1.0002,1.0001,.99993]
    for mode in ("all","sale","month"):
        def margin(t):
            profits=pricing(620000,ratios,t,0)
            return sum(profits)-removal(profits,names,mode)[1]
        cap=max((t for t in range(401) if margin(t)>0),default=None)
        observed=tolerance({},mode,CASES["small"],0,0,v,ratios,names,.9)[0]
        ok("exhaustive slippage "+mode,cap==observed["cap_q"])
    return passed
