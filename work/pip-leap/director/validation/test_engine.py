"""Synthetic independent verifier, no file/network access."""
from dataclasses import replace
from fractions import Fraction as F
from engine import Bar, Signals, SYMS, RULES, THRESH, OPENING, bootstrap, make_signals, run, rank_rules
S,E=240,288
def tape():
    return {s:[Bar(k*3600,1000,1010,990,1000) for k in range(E)] for s in SYMS}
def reset():
    global b,q
    b=tape()
    q={i:Signals(dict.fromkeys(RULES),{"C04":set(),"C02":set()}) for i in range(S-1,E)}
def signal(r,a,e=S+1): q[e-2].entry[r]=a
def sim(r,end=E,**kw):return run(b,q,S,end,r,**kw)
rates={s:F(1) for s in SYMS}
rates["ETH"]=F(95,100)
assert rank_rules(rates,True)[0]["LAGGARD"] is None
assert rank_rules(rates,True)[0]["RELATIVE"] is None
rates={s:F(103,100) for s in SYMS}
rates["ETH"]=rates["SOL"]=F(1)
row,drops=rank_rules(rates,True)
assert row["LAGGARD"]=="ETH" and row["RELATIVE"]=="BNB"
assert "BTC" not in drops and "ZEC" in drops
assert rank_rules(rates,False)[0]["RELATIVE"] is None
rates={s:F(1) for s in SYMS}
rates["ETH"]=1+THRESH
assert rank_rules(rates,True)[0]["C02"] is None
rates["ETH"]+=F(1,10**20)
assert rank_rules(rates,True)[0]["C02"]=="ETH"
reset()
b["BTC"]=[Bar(j*3600,1000+j,1200+j,800+j,1000+j) for j in range(E)]
for a in ("ETH","SOL"):b[a][S-1]=Bar((S-1)*3600,1000,1500,980,1200)
before=make_signals(b,S,E)
assert before[S-1].entry["C04"]==before[S-1].entry["RELATIVE"]=="ETH"
assert before[S].entry["RELATIVE"] is None
b["ETH"][S]=Bar(S*3600,1000,2000,400,900)
after=make_signals(b,S,E)
assert before[S-1]==after[S-1] and "ETH" in after[S].exit["C04"]
b["ETH"][S-1]=Bar((S-1)*3600,1000,1500,980,1010)
assert make_signals(b,S,E)[S-1].entry["C04"]=="SOL"
for field,value in [("l",0),("o",1100),("h",float("nan")),("t",(S-1)*3600)]:
    altered=tape()
    altered["BTC"][S]=replace(altered["BTC"][S],**{field:value})
    try:make_signals(altered,S,E)
    except ValueError:pass
    else:raise AssertionError(field)
reset()
for r,held in [("LAGGARD",6),("RELATIVE",24),("C02",12)]:
    signal(r,"BNB")
    result,rows,curve=sim(r)
    z=rows[0]
    assert (z.decision,z.buy,z.sell,z.reason)==(S-1,S+1,S+1+held,"timer")
    assert result["net"]==820000*998//1002-820000==result["market"]
    assert curve[0]==OPENING
    d=sim(r,lag=0)[1][0]
    assert (d.buy,d.sell)==(S,S+held)
reset()
for k,low in [(S,50),(S+1,850)]:b["BNB"][k]=replace(b["BNB"][k],l=low)
signal("LAGGARD","BNB")
signal("LAGGARD","ETH",S+2)
result,rows,curve=sim("LAGGARD")
assert (rows[0].sell,rows[0].reason)==(S+2,"low")
assert rows[1].buy==S+2 and rows[1].principal==(OPENING+rows[0].net)//10
assert rows[0].market<rows[0].market_close and curve[1]==OPENING+rows[0].net
signal("LAGGARD","BNB",S+2)
assert sim("LAGGARD")[0]["count"]==1
b["BNB"][S+1]=replace(b["BNB"][S+1],l=710)
assert sim("LAGGARD",bps=0)[1][0].net==-237800
reset()
signal("LAGGARD","SOL")
signal("LAGGARD","SOL",S+7)
assert sim("LAGGARD")[0]["count"]==1
signal("LAGGARD","TAO",S+7)
rows=sim("LAGGARD")[1]
assert rows[1].buy==rows[0].sell
for r in ("C02","C04"):
    reset()
    signal(r,"TAO")
    q[S+1].exit[r].add("TAO")
    signal(r,"BNB",S+4)
    signal(r,"SOL",S+5)
    rows=sim(r)[1]
    assert (rows[0].reason,rows[0].exit_decision,rows[0].sell)==("signal",S+1,S+3)
    assert (rows[1].decision,rows[1].symbol,rows[1].buy)==(S+3,"SOL",S+5)
    if r=="C04":assert (rows[1].reason,rows[1].sell)==("forced",E)
reset()
signal("C02","BTC")
q[S+12].exit["C02"].add("BTC")
b["BTC"][S+2]=replace(b["BTC"][S+2],l=700)
assert sim("C02")[1][0].reason=="timer"
assert sim("C02",stop_all=True)[1][0].reason=="low"
reset()
signal("C02","BTC",E-12)
b["BTC"][E-1]=replace(b["BTC"][E-1],c=1045,h=1045)
result,rows,_=sim("C02",bps=0)
assert result["net"]==36900 and rows[0].sell==E
assert sim("C02",E-1)[0]["count"]==0
reset()
signal("RELATIVE","BTC")
result,rows,_=sim("RELATIVE",stress=True)
assert rows[0].principal==723662 and result["net"]==-29263
assert bootstrap([3]*730,1,100)==[2190,2190]
assert bootstrap([1,2,3,4,5,6,7],2,100)==[28,28]
print("Synthetic role, threshold, timing, flooring, gap and resampling checks passed.")
