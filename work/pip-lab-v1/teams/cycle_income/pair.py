"""Two joint payment deadlines impose an upper bound on all daily-close sales."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive import *
from resolve import START_AT,FINISH,TICKET,Lot,PASSIVE,over,sold_values,Fraction,random,pins
PAIR="c65d11911e966a40c5869197e3fb8ca85cf7c0b5fb49c328f4387bf43ab0cbc2"
PREVIOUS="5db4dd6e58c0f03945eea5e2b70b0bc3e2ebf52c51384cc5f1ac66b5d8066df9"

def assets():
    prior=json.loads(read(HOME/"ResolveResults.json",PREVIOUS))
    require(pin("ResolveSeal.json",pins())==prior["lock"],"earlier lock")
    for f,d in prior["files"].items():read(HOME/f,d)
    read(HOME/"PairPlan.md",PAIR)
    return {"protocol":PAIR,"implementation":sha(read(HOME/"pair.py")),"earlier":PREVIOUS}
def get_slice(target,profit):
    # Integer b offered, floor(b * gross_ratio) - b = floor(b * (gross_ratio - 1)).
    if target<=0:return 0
    require(profit>0,"no profit")
    n=target*TICKET*profit.denominator
    proposed=(n+profit.numerator-1)//profit.numerator
    require((proposed-1)*profit<target*TICKET<=proposed*profit,"minimal quantity")
    return proposed
def fixtures():
    rng=random.Random(501)
    for _ in range(1000):
        target=rng.randint(1,GOAL)
        profit=Fraction(rng.randint(1,10000),rng.randint(1,10000))*TICKET
        q=get_slice(target,profit)
        v=1+profit/TICKET
        require(int(q*v)-q>=target>int((q-1)*v)-q+1,"rounded unit")
    return 1000
def solve(data,bp):
    grid=[START_AT+DAY*i for i in range((FINISH-START_AT).days+1)]
    slices=[[d for d in grid if d<date(2021,4,1)],[d for d in grid if date(2021,4,1)<=d<date(2021,5,1)],
            [d for d in grid if d>=date(2021,5,1)]]
    require(slices[0]+slices[1]+slices[2]==grid,"partition")
    p={s:data[s][START_AT].op for s in PASSIVE}
    price_days={s:[max(period,key=lambda d:data[s][d].cl) for period in slices]for s in PASSIVE}
    def hypothetical(s,d):
        return Fraction(TICKET*data[s][d].cl*(10000-bp)**2,p[s]*10**8)-TICKET
    gain={s:[max(Fraction(0),hypothetical(s,d))for d in days]for s,days in price_days.items()}
    x,y,z=gain["BNB"]
    require(z>=y>=x>0,"weights")
    a,b=z/x,z/y
    weighted={s:(a*u,b*v,w) for s,(u,v,w)in gain.items()}
    require(max(weighted["BTC"])==weighted["BTC"][0] and max(weighted["ETH"])==weighted["ETH"][2],"binding coins")
    max_per_month=sum(max(t)for t in weighted.values())/(9+2*a+b)
    cert=[bp,a.numerator,a.denominator,b.numerator,b.denominator,max_per_month.numerator,
          max_per_month.denominator,int(max_per_month<GOAL)]
    appendix=[[bp,s,i+1,dt,p[s],data[s][dt].cl,
               gain[s][i].numerator,gain[s][i].denominator,int(max(weighted[s])==weighted[s][i])]
              for s in PASSIVE for i,dt in enumerate(price_days[s])]
    first=get_slice(2*GOAL-int(gain["BTC"][0]),x)
    second=get_slice(GOAL,y)
    require(0<first+second<TICKET,"allocation")
    plan={"BTC":((0,TICKET),),"BNB":((0,first),(1,second),(2,TICKET-first-second)),"ETH":((2,TICKET),)}
    orders=sorted((price_days[s][which],s,qty) for s,sales in plan.items() for which,qty in sales)
    left={s:TICKET for s in PASSIVE}
    for s in PASSIVE:require(not over(Lot(START_AT,p[s],TICKET),bp,data[s][START_AT-2*DAY].vol),"initial order")
    cash=START-3*TICKET
    legs=[];months=[]
    flow=net=flags=0
    for dt in grid:
        for d,s,basis in orders:
            if d!=dt:continue
            require(0<basis<=left[s],"slice ownership")
            left[s]-=basis
            parcel=Lot(START_AT,p[s],basis)
            price=data[s][d].cl
            credit=sold_values(parcel,bp,100*price)[0]
            flag=int(over(parcel,bp,data[s][d-2*DAY].vol))
            cash+=credit;flow+=credit;net+=credit-basis;flags+=flag
            legs.append([bp,d,s,basis,credit,credit-basis,price,flag])
        if (dt+DAY).day==1:
            cash-=GOAL
            settled=cash+sum(left.values())
            mark=cash+sum(sold_values(Lot(START_AT,p[s],left[s]),bp,100*data[s][dt].cl)[0]for s in PASSIVE)
            bad=int(cash<0 or min(settled,mark)<START or flags>0)
            months.append([bp,dt.isoformat()[:7],flow,net,cash,settled,mark,bad,flags])
            flow=net=flags=0
    require(sum(left.values())==0 and len(legs)==5 and len(months)==12 and
            sum(x[5]for x in legs)==cash+12*GOAL-START,"settle")
    if not any(row[7]for row in months):require(max_per_month>=GOAL,"invalid upper bound")
    return cert,appendix,months,legs
def score(create):
    seal=pin("PairSeal.json",assets())
    data,_=load()
    claims=[];gains=[];m=[];s=[]
    for bp in (0,20,50):
        c,g,z,o=solve(data,bp)
        claims.append(c);gains.extend(g);m.extend(z);s.extend(o)
        print(bp,"monthly ceiling",c[5]/c[6]/MONEY,"end",z[-1][4]/MONEY,
              "earliest fail",next((r[1]for r in z if r[7]),None),"smallest settled",min(r[5]for r in z)/MONEY,
              "minimum marked",min(r[6]for r in z)/MONEY)
    files={"Pair":("bp a_num a_den b_num b_den upper_num upper_den excludes",claims),
           "Schedule":("bp month credit net free settled marked fail excess",m),
           "SaleLimits":("bp date symbol basis credit net e8 excess",s),
           "Terms":("bp symbol block date entry_e8 sale_e8 gain_num gain_den binding",gains)}
    require(pin("PairSeal.json",assets())==seal,"changed program")
    locked={k+".csv":save(k+".csv",table(fields.split(),values),create)for k,(fields,values)in files.items()}
    print(save("PairResults.json",dict(seal=seal,checks=fixtures(),files=locked),create))
if __name__=="__main__":
    interpreter()
    mode,=sys.argv[1:]
    if mode=="lock":print(pin("PairSeal.json",assets(),True),fixtures())
    elif mode in ("score","check"):score(mode=="score")
    else:raise ValueError("lock, score or check")
