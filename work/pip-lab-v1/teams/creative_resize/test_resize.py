"""PIP-175 discontinuities, affordability, order, and fees."""
from fractions import Fraction
from datetime import date,timedelta
from types import SimpleNamespace
from resize import allowance,fill,rank,run,INITIAL,SMALL,LARGE,FEES
from seal import HERE,need,digest,lock,freeze


def tests():
    freeze()
    passed=[]
    def expect(label,ok):
        need(ok,label)
        passed.append(label)
    for cost,(bp,f) in FEES.items():
        for amount,mode in [(SMALL,"Fixed42"),(LARGE,"Fixed62")]:
            edge=(amount+2*f)*10
            value,cap=allowance(mode,edge,edge,f)
            expect(cost+mode+" edge",value==amount and cap==amount+2*f)
            expect(cost+mode+" short",allowance(mode,edge-1,edge-1,f)[0]==0)
            expect(cost+mode+" free",allowance(mode,edge,amount+2*f-1,f)[0]==0)
            expect(cost+mode+" flexible",allowance("Flexible",edge-1,edge-1,f)[0]==
                   (0 if amount==SMALL else amount-10_000))
            for cut in (0,15):
                gross,net,credit=fill(amount,85,100,cost,cut)
                ref=Fraction(amount*85,100)*Fraction(10000-bp,10000)**2*Fraction(10000-cut,10000)
                expect(cost+mode+" floor "+str(cut),credit==int(ref) and net==credit-amount-2*f and
                       gross==-amount*15//100 and net<gross)
    expect("Absolute ceiling",allowance("Flexible",20_000_000,20_000_000,3100)==(LARGE,820_000))
    expect("Below floor",allowance("Flexible",1_000_000,1_000_000,6200)[0]==0)
    day=date(2024,1,1)
    names=["DA","CA","BA","AA"]
    def bar(n):
        return SimpleNamespace(o=n,c=n,l=n,h=n)
    sample={t:{day-timedelta(days=30):bar(100),day-timedelta(days=2):bar(110),day:bar(99)}
            for t in names}
    sample["AA"][day-timedelta(days=2)]=bar(100)
    expected=["BA","CA","DA"]
    expect("Positive only and alphabetical ties",rank(sample,names,day)==expected)
    sample["DA"][day]=bar(9000)
    expect("No same-day price in ranking",rank(sample,names,day)==expected)
    # Same synthetic feed for 1,065 days. First week tests stop equality, opening gap and no reentry.
    days=[day+timedelta(days=n) for n in range(-30,1065)]
    names=list("ABCDEFGHIJKL")
    px={t:{d:bar(100 if d<day-timedelta(days=2) else 120) for d in days} for t in names}
    px["A"][day].l=102
    px["B"][day+timedelta(days=7)]=bar(101)
    px["C"][day+timedelta(days=7)]=bar(102)
    example=run(px,{t:5_000_000 for t in names},"later","standard","Flexible")
    orders=example[1]
    expect("Stop at exact entry low",orders[0]["reason"]=="stop" and orders[0]["elapsed"]==0)
    expect("Opening gap before weekly sales",orders[1]["reason"]=="gap" and orders[1]["gross"]<-93000)
    expect("Opening threshold equality",orders[2]["reason"]=="gap" and orders[2]["gross"]==-93000)
    expect("No opening gap repurchase",example[4][1]["open_after"]=="A")
    expect("Three slots share cash",example[0]["max_positions"]==3 and
           orders[0]["cash"]==INITIAL-3*(LARGE+6200)+orders[0]["credit"])
    print(len(passed),"PIP-175 boundary checks passed.")
    return passed


if __name__=="__main__":
    tests()
