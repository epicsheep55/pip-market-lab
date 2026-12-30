"""One known-hindsight witness and a weighted upper bound for all sale schedules."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive import *
from portfolio import Lot,over,sold_values,new_ticket,FRESH,PASSIVE
from experiment import PROTOCOL
from max_sales import commitment as highspec
from fractions import Fraction
import random
METHOD="5fea09609dce3b45244fb0a52cb9eebad8de10de8600d64ecba8b4f94bfc28da"
BASEPIN="c53e0a89723379f1d10056bf48b9c039c98f45791c70b30ca6f4151b54be3813"
SLICES={date(2021,2,19):("BNB",28),date(2021,2,21):("BTC",100),date(2021,4,12):("BNB",10),
        date(2021,5,10):("BNB",62),date(2021,11,10):("ETH",100)}
START_AT,FINISH=FRESH["2021-02"]
TICKET=3100*MONEY
YEAR=12*GOAL

def pins():
    previous=json.loads(read(HOME/"HighResults.json",BASEPIN))
    require(pin("HighSeal.json",highspec())==previous["lock"],"prior method")
    for n,d in previous["files"].items():read(HOME/n,d)
    read(HOME/"UnresolvedPlan.md",METHOD)
    return dict(protocol=PROTOCOL,method=METHOD,previous=BASEPIN,
                scripts={n:sha(read(HOME/n))for n in ("archive.py","portfolio.py","resolve.py")})

def px(bar,c):
    require(c in ("high","close"),"price")
    return bar.cl if c=="close"else bar.high

def optimistic(pair,need):
    opts={Fraction(1)}|{B/A for A,B in pair if A>0}
    require(all(0<=A<=B for A,B in pair) and min(opts)>=1,"dominance")
    v=sorted((sum(max(t*A,B)for A,B in pair)-(t-1)*need,t)for t in opts)
    return v[0]
def floor(x):return x.numerator//x.denominator

def synthetic():
    require(optimistic([(Fraction(1),Fraction(2)),(Fraction(3),Fraction(3))],4)==(4,2),"bound break")
    require(optimistic([(Fraction(0),Fraction(1))],1)==(1,1),"infeasible prefix check separate")
    rnd=random.Random(221)
    for _ in range(1000):
        items=[(a,Fraction(a+rnd.randint(0,200)))for a in (Fraction(rnd.randint(0,150))for _ in PASSIVE)]
        shares=[Fraction(rnd.randint(0,100),100)for _ in PASSIVE]
        earned=sum(a*p for (a,b),p in zip(items,shares))
        final=earned+sum(b*(1-p)for (a,b),p in zip(items,shares))
        demand=floor(earned)
        answer,t=optimistic(items,demand)
        require(answer>=final and t>=1,"feasible schedule incorrectly rejected")
        for q in (Fraction(1),Fraction(3,2),Fraction(2),Fraction(10,3)):
            require(answer<=sum(max(q*a,b)for a,b in items)-(q-1)*demand,"missed minimum")
    return 1002

def testcase(data,reg,bp):
    days=[START_AT+i*DAY for i in range((FINISH-START_AT).days+1)]
    require(days[0].weekday()==0 and len(days)==365,"timing")
    op={s:data[s][START_AT].op for s in PASSIVE}
    left=dict.fromkeys(PASSIVE,TICKET)
    for s in PASSIVE:
        require(not over(Lot(START_AT,op[s],TICKET),bp,data[s][START_AT-2*DAY].vol),"excess purchase")
    ledger=[];orders=[];bounds=[]
    cash=START-3*TICKET
    net=credit=flags=0
    for d in days:
        if d in SLICES:
            s,n=SLICES[d]
            slice=Lot(START_AT,op[s],TICKET*n//100)
            require(left[s]>=slice.debit,"sold too much")
            value=px(data[s][d],reg)
            amount,_=sold_values(slice,bp,value*100)
            excess=int(over(slice,bp,data[s][d-2*DAY].vol))
            left[s]-=slice.debit
            cash+=amount;credit+=amount;net+=amount-slice.debit;flags+=excess
            orders.append([reg,bp,d,s,n,op[s],value,slice.debit,amount,amount-slice.debit,left[s],excess])
        if (d+DAY).day==1:
            cash-=GOAL
            settled=cash+sum(left.values())
            marked=cash+sum(sold_values(Lot(START_AT,op[s],left[s]),bp,data[s][d].cl*100)[0]for s in PASSIVE)
            fail=int(cash<0 or min(marked,settled)<START or flags>0)
            ledger.append([reg,bp,d.isoformat()[:7],credit,net,cash,settled,marked,fail,flags])
            net=credit=flags=0
    require(not any(left.values())and len(ledger)==12 and cash==START-YEAR+sum(o[9]for o in orders),"quantity reconciliation")
    value={}
    for s in PASSIVE:
        series=[Fraction(TICKET*px(data[s][d],reg)*(10_000-bp)**2,op[s]*100_000_000)-TICKET for d in days]
        value[s]=series
    maxes={s:max(0,*v)for s,v in value.items()}
    for j,d in enumerate(days):
        if (d+DAY).day!=1 or d==FINISH:continue
        m=len(bounds)+1
        gain=[(max(Fraction(0),*value[s][:j+1]),maxes[s])for s in PASSIVE]
        prefix=sum(a for a,b in gain)
        upper,t=optimistic(gain,m*GOAL)
        bounds.append([reg,bp,m,t.numerator,t.denominator,floor(upper),floor(prefix),int(prefix<m*GOAL),int(upper<YEAR)])
        require(upper>=sum(l[4]for l in ledger) or sum(l[4]for l in ledger[:m])<m*GOAL,"witness contradicts bound")
    require(len(bounds)==11,"months")
    return ledger,orders,bounds

def score(create):
    locked=pin("ResolveSeal.json",pins())
    data,_=load()
    outcomes=[];orders=[];bounds=[]
    for p in ("high","close"):
        for bp in (0,20,50):
            l,s,b=testcase(data,p,bp)
            outcomes+=l;orders+=s;bounds+=b
    tables={"Example":("price bp month credit net free settled marked fail excess",outcomes),
            "SellSlice":("price bp date symbol share entry_e8 sell_e8 debit credit net unsold_basis excess",orders),
            "LimitsByMonth":("price bp m t_num t_den upper prefix_max prefix_fail annual_fail",bounds)}
    require(locked==pin("ResolveSeal.json",pins()),"changed implementation")
    files={k+".csv":save(k+".csv",table(schema.split(),r),create)for k,(schema,r)in tables.items()}
    print("comparison",save("ResolveResults.json",dict(lock=locked,checks=synthetic(),files=files),create))
    for p in ("high","close"):
        for bp in (0,20,50):
            m=[o for o in outcomes if o[:2]==[p,bp]]
            x=[o for o in bounds if o[:2]==[p,bp]]
            print(p,bp,"paid",sum(r[8]==0 for r in m),"min settled",min(r[6]for r in m),"lowest marked",
                min(r[7]for r in m),"end",m[-1][5],"bound",min(x,key=lambda u:u[5]),"first fail",next((r[2]for r in x if r[7]),None))
if __name__=="__main__":
    interpreter()
    mode,=sys.argv[1:]
    if mode=="lock":print(pin("ResolveSeal.json",pins(),True),synthetic())
    elif mode in ("score","check"):score(mode=="score")
    else:raise ValueError("lock, score or check")
