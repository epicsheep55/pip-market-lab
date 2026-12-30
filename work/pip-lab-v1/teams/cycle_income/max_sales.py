"""Check passive prefix maxima with integer products, recomputing each prefix independently."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive import require,save,read,HOME,load,interpreter,sha,pin,table,DAY,MONEY,GOAL,START
from experiment import precommit,PROTOCOL
from portfolio import PRIMARY,FRESH,PASSIVE
from math import prod,gcd
from fractions import Fraction
import random
AGREED="64b50912bcbfaa962709f5f6d8664aa5106c679fb82f3b21c135d91ca1f8cbf3"
def commitment():
    require(pin("Protocol.json",precommit())==PROTOCOL,"original study")
    read(HOME/"independent/checkpoints/Plan.md",AGREED)
    return {"original":PROTOCOL,"scope":AGREED,"code":sha(read(HOME/"max_sales.py")),
            "reader":sha(read(HOME/"archive.py")),"dates":sha(read(HOME/"portfolio.py"))}

def bound(pairs):
    whole=prod(opening for opening,_ in pairs)
    total=3100*MONEY*sum((peak-opening)*(whole//opening)for opening,peak in pairs)
    require(total>=0 and whole>0,"positive sale bound")
    g=gcd(total,whole)
    return total//whole,total//g,whole//g

def fixtures():
    rng=random.Random(221)
    for _ in range(2000):
        basket=[(e,e+rng.randint(0,10**13))for e in rng.sample(range(1,10**13),3)]
        trial=sum(Fraction(3100*MONEY*(b-a),a)for a,b in basket)
        require(bound(basket)==(int(trial),trial.numerator,trial.denominator),"rounding")
    require(bound([(31,71),(2,2),(3,3)])[0]==GOAL,"exact hit")
    require(bound([(31*10**9,71*10**9-1),(2,2),(3,3)])[0]==GOAL-1,"barely short")
    return 2002

def study(create):
    lock=pin("HighSeal.json",commitment())
    bars,_=load()
    allrows=[];cohorts=[];figures=[];rationals=[]
    for p,(start,stop)in (PRIMARY|FRESH).items():
        first=start+DAY*((7-start.weekday())%7)
        require(first.weekday()==0 and first<=stop,"valid first day")
        grid=[first+i*DAY for i in range((stop-first).days+1)]
        months=[d for d in grid if (d+DAY).day==1]
        first_miss=""
        outcomes=[]
        for k,last in enumerate(months,1):
            stamp=last.isoformat()[:7]
            inputs=[]
            for name in PASSIVE:
                px=bars[name]
                purchase=px[first].op
                peak=max(grid[:(last-first).days+1],key=lambda t:px[t].high)
                price=px[peak].high
                require(first<=peak<=last and price>=purchase,"reference high")
                inputs.append((purchase,price))
                figures.append([p,stamp,name,first,purchase,peak,price])
            cap,n,den=bound(inputs)
            threshold=GOAL*k
            fail=int(n<threshold*den)
            if fail and not first_miss:first_miss=stamp
            outcomes.append(fail)
            allrows.append([p,stamp,k,threshold,cap,threshold-cap,fail])
            rationals.append([p,stamp,n,den])
        cohorts.append([p,first,len(months),first_miss,int(not any(outcomes[:12])),int(not any(outcomes)),cap])
    rows={"Checkpoints":("period month k required upper gap deficit",allrows),
        "Ceilings":("period first months first_failure through12 through_all terminal_high",cohorts),
        "Highest":("period month symbol buy entry_e8 max_day high_e8",figures),
        "Exact":("period month numerator denominator",rationals)}
    require(len(allrows)==1030 and len(cohorts)==75 and len(figures)==3090 and len(rationals)==1030,"coverage")
    require(lock==pin("HighSeal.json",commitment()),"measurement changed")
    seals={k+".csv":save(k+".csv",table(schema.split(),records),create)for k,(schema,records)in rows.items()}
    print(save("HighResults.json",dict(lock=lock,checks=fixtures(),files=seals),create))
    print("first month pass",sum(1 for r in allrows if r[0]in FRESH and r[2]==1 and not r[-1]),
          "12-month passes",[c[0]for c in cohorts if c[4]],"terminal only",sum(c[6]>=GOAL*12 for c in cohorts[3:]))
    print("initial cohorts",cohorts[:3])
if __name__=="__main__":
    interpreter()
    mode,=sys.argv[1:]
    if mode=="lock":print(pin("HighSeal.json",commitment(),True),fixtures())
    elif mode in ("score","check"):study(mode=="score")
    else:raise ValueError("lock, score or check")
