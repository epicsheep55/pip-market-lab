"""Full calendar decomposition. This module never picks a policy."""
from pathlib import Path
import sys,math,json
from collections import Counter
H=Path(__file__).resolve().parent
L=H.parent.parent
sys.path.insert(0,str(H.parent))
from model import D,D0,YEARS,START,RATES,M,check,near,fmt,hashof,encode,js,keep,import_data,seal,csvrows
N=len(YEARS)
ALL=(1<<N)-1
TARGET=D(520000)
def pins():
    check(hashof(H.parent/'Freeze.json')=='beb186aae2064854bf83b55b32696a9ddb405dae822b2c748fc1623ec0c41fd8','source')
    check(json.loads((H.parent/'Freeze.json').read_bytes())==seal(),'inputs')
    receipt=H.parent/'Receipt.json'
    check(hashof(receipt)=='f3dc495fa612f6e62da0a2ab93fdef10495262e4823d6bafcfdd0419dc4faaec','parent')
    for p,c in json.loads(receipt.read_bytes()).items():check(hashof(H.parent/p)==c,p)
    return {p.relative_to(L).as_posix():hashof(p) for p in [receipt,H/'Plan.md',H/'split.py']}

def allocate(values,n):
    # All orders of introducing one delay at a time, grouped by which years precede it.
    out=[]
    for i in range(n):
        count=Counter()
        contrib=[D0]*n
        for m in range(1<<n):
            if (1<<i)&m:continue
            r=m.bit_count()
            contrib[r]+=values[m]-values[m+(1<<i)]
            count[r]+=1
        check(all(count[r]==math.comb(n-1,r)for r in range(n)),'subset weights')
        out.append(sum(a/count[r]for r,a in enumerate(contrib))/n)
    near(sum(out),values[0]-values[-1])
    return out

def tests():
    check(allocate(list(map(D,[5,1,7,3])),2)==[4,-2],'opposition')
    check(allocate(list(map(D,[6,6,6,0])),2)==[3,3],'interaction')
    check(allocate([D(22)]*16,4)==[0]*4,'no movement')
    check(allocate(list(map(D,[20,20,20,20,20,20,20,11])),3)==[3]*3,'triple')

def factors(db,rate,omit):
    calendar,q,tickers,actions,release=db
    # Each coefficient is per dollar of stock after paying for the buy.
    coeff={}
    for y in YEARS:
        for wait in [0,1]:
            bundle=[t for t in tickers[y] if t!=omit]
            opened=calendar[y,wait]
            closed=calendar[y,12]
            stock=sum(q[y,t][12]/q[y,t][wait] for t in bundle)
            free=D0
            barred=[]
            for year,t,ex,pay,z in actions:
                if year!=y or t not in bundle or ex<=opened:continue
                amount=z/q[y,t][wait]
                if pay<closed:free+=amount
                else:barred.append((pay,amount))
            coeff[y,wait]=(len(bundle),stock*(1-rate)+free,barred)
    return coeff

def one(variables,rate,dates,mask):
    free=START
    claims=[]
    history=[]
    for i,y in enumerate(YEARS):
        wait=(mask>>i)&1
        available,kept=free,D0
        for pay,claim in claims:
            check(pay<dates[0][y,12],'claim unresolved at next sale')
            if wait and pay<dates[4][y-1]:available+=claim
            else:kept+=claim
        k,total,later=variables[y,wait]
        part=available/3
        ticket=(part-1)/(1+rate)
        check(ticket>=25,'minimum')
        free=kept+ticket*total-k+(3-k)*part
        claims=[(day,ticket*v) for day,v in later]
        history.append(free+sum(v for day,v in claims))
    return history

def run_case(db,cost,omit):
    rate=RATES[cost]
    coeff=factors(db,rate,omit)
    vals=[]
    rows=[]
    src=csvrows(M/'Years.csv')
    src2=csvrows(H.parent/'Months.csv')
    early=[r['net']for r in src if r['policy']=='keep' and r['omit']==omit and r['cost']==cost]
    late=[r['net']for r in src2 if r['mode']=='reinvest' and r['omit']==omit and r['cost']==cost and r['month']=='12']
    check(len(early)==len(late)==N,'comparisons')
    for mask in range(1<<N):
        years=one(coeff,rate,db,mask)
        val=years[-1]
        vals.append(val)
        if mask in (0,ALL):
            old=early if mask==0 else late
            check([fmt(x) for x in years]==[fmt(D(x))for x in old],'failed endpoint')
        rows.append(dict(cost=cost,omit=omit,mask=mask,late_years=' '.join(str(y) for k,y in enumerate(YEARS) if mask&(1<<k)),
                         late_count=mask.bit_count(),end=fmt(val),pass_target=int(val>=TARGET)))
    avg=allocate(vals,N)
    count={}
    for i in range(N+1):
        group=[x for m,x in enumerate(vals)if m.bit_count()==i]
        check(len(group)==math.comb(N,i),'coverage')
        count[i]=dict(size=len(group),hits=sum(x>=TARGET for x in group))
    panel={}
    for i,y in enumerate(YEARS):
        each=vals[1<<i]
        back=vals[ALL^(1<<i)]
        panel[y]=dict(only_late=fmt(each),only_early=fmt(back),removes=vals[0]>=TARGET>each,
                      restores=back>=TARGET>vals[-1],average_effect=fmt(avg[i]),
                      half=vals[0]>vals[-1]and 2*avg[i]>vals[0]-vals[-1])
    return dict(early=fmt(vals[0]),late=fmt(vals[-1]),difference=fmt(vals[0]-vals[-1]),
                early_first_only=fmt(vals[ALL-1]),by_count=count,by_year=panel),rows

def main(arg):
    check(sys.version_info[:2]==(3,12) and sys.flags.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site,'3.12 -B -I -S')
    check(arg in (['freeze'],['score'],['check']),'argument')
    tests()
    keep(H/'Freeze.json',js(pins()),arg==['freeze'])
    print(hashof(H/'Freeze.json'))
    if arg==['freeze']:return
    db=import_data()
    sets={}
    items=[]
    for omit in ['none','AMD']:
        for cost in RATES:
            u,r=run_case(db,cost,omit)
            sets[cost+'/'+omit]=u
            items+=r
            print(cost,omit,u['early'],u['late'],sum(z['hits']for z in u['by_count'].values()),u['early_first_only'])
    out=dict(cases=sets,dominant=[y for y in YEARS if all(sets[k+'/none']['by_year'][y]['half']
               and sets[k+'/none']['by_year'][y]['removes'] for k in RATES)])
    for file,b in [('Values.csv',encode(items)),('Results.json',js(out))]:
        keep(H/file,b,arg==['score'])
    keep(H/'Receipt.json',js({p:hashof(H/p) for p in ('Values.csv','Results.json','Freeze.json')}),arg==['score'])
    print('dominant',out['dominant'],'seal',hashof(H/'Receipt.json'))
if __name__=='__main__':main(sys.argv[1:])
