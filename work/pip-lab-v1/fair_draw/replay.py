"""Fixed clocks, fixed turnover, uniform random symbol instead of the model pick."""
import sys, random, math, json, collections, statistics
from pathlib import Path
HERE=Path(__file__).resolve().parent
J=HERE.parent/'jev_replay'
sys.path.insert(0,str(J))
from price import checked, check, digest, net, SYMS, CASH, eligible, CAL, CHARGES, day
from sources import fresh as unused
N=200_000
PLAN='4cfc9b8bb718d0d6212bc3c3c4b1ebe4ed86c3b735bf75b3e145888f22f69db0'
RECORD='cab0d2c5dd2130bdcb4bcb3433cdc158e936dc1d2a06028837065ff5c6610396'
def pinned(p,h):
    check(p.resolve()==p and digest(p.read_bytes())==h)
    return p.read_bytes()
def once(n,x):
    p=HERE/n
    check(p.resolve()==p and p.parent==HERE)
    b=(json.dumps(x,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    check(p.read_bytes()==b)
    return digest(b)
def prices():
    pinned(HERE/'Plan.md',PLAN)
    book=json.loads(pinned(J/'Recorded.json',RECORD))
    schedule=json.loads(pinned(J/'Calendar.json',CAL))['periods']
    with checked()as d:
        allp=[]
        for i,p in enumerate(schedule):
            first=p['schedule'][:100]
            check(len(first)==100 and len(book[i]['standard'])>=100)
            stamps=[x['t']for x in first]
            check(len(set(stamps))==100)
            raw=d.execute('''SELECT epoch_ns(ts)//1000000000 AS stamp,symbol,ret_15m_bp
               FROM read_parquet(?) WHERE stamp IN (SELECT unnest(?)) ORDER BY stamp, symbol''',
                [str(J/'public/intraday_outcomes.parquet'),stamps]).fetchall()
            check(len(raw)==600)
            rows=[]
            for j,x in enumerate(first):
                rec=book[i]['standard'][j]
                check(x['t']==rec['t'] and x['s']==rec['symbol'])
                sub=raw[j*6:(j+1)*6]
                check(tuple(s for t,s,r in sub if t==x['t'] and r!=None and math.isfinite(r))==SYMS)
                priced={k:[net(r,*CHARGES[k]) for _,_,r in sub] for k in ('standard','gross')}
                pick=SYMS.index(x['s'])
                check(priced['standard'][pick]==rec['net'] and priced['gross'][pick]==rec['raw'])
                check(sum(priced['standard'])-rec['net']==rec['peers_x5'])
                rows.append(dict(date=day(x['t']),utc=x['t'],chosen=pick,**priced))
            allp.append(rows)
    return allp

def exact(values,selected):
    # Each row describes a different date. The floor account is a feasibility bound, not a forecast.
    lo=hi=0
    for row in values:
        check(eligible(CASH+lo,3100))
        lo+=min(row)
        hi+=max(row)
    m=sum(map(sum,values))
    var36=sum(6*sum(x*x for x in row)-sum(row)**2 for row in values)
    rotations=[sum(row[selected[(i+shift)%100]] for i,row in enumerate(values)) for shift in range(100)]
    return dict(pick=rotations[0],mean_x6=m,variance_x36=var36,
        expected=m/6,sd=math.sqrt(var36)/6,minimum=lo,maximum=hi,
        rotation_average=sum(rotations)/100,rotations_better=sum(x>rotations[0]for x in rotations),
        rotations_tied=rotations.count(rotations[0]),rotations_positive=sum(x>0 for x in rotations),rotation_values=rotations)
def draw(rows,seed):
    selected=[x['chosen'] for x in rows]
    cases=['standard','gross']
    figures={k:exact([x[k] for x in rows],selected)for k in cases}
    data=[[c for c in zip(x['standard'],x['gross'],strict=True)] for x in rows]
    rng=random.Random(seed)
    counts={k:[]for k in cases}
    choose=rng.randrange
    for _ in range(N):
        net_total=gross_total=0
        for row in data:
            a,b=row[choose(6)]
            net_total+=a
            gross_total+=b
        counts['gross'].append(gross_total)
        counts['standard'].append(net_total)
    for k in cases:
        distribution=sorted(counts[k])
        test=figures[k]
        x=test['pick']
        mean=sum(distribution)/N
        se=test['sd']/math.sqrt(N)
        check(abs(mean-test['expected'])<=6*se)
        check(test['minimum']<=distribution[0]<=distribution[-1]<=test['maximum'])
        ahead=sum(v>x for v in distribution)
        ties=distribution.count(x)
        test.update(simulated=dict(n=N,mean=mean,mean_se=se,positive=sum(q>0 for q in distribution),
           below_cash=sum(q<0 for q in distribution),ahead=ahead,tied=ties,beaten=N-ahead-ties,
           q05=distribution[N//20-1],q50=distribution[N//2-1],q95=distribution[19*N//20-1],
           low=distribution[0],high=distribution[-1]))
    target=figures['standard']
    x=target['pick']
    ok=x>max(0,target['expected'],target['rotation_average']) and target['simulated']['beaten']*20>19*N
    return dict(seed=seed,tests=figures,passed=ok)

if __name__=='__main__':
    x=prices()
    inputs=once('Values.json',dict(symbols=SYMS,records=x,plan=PLAN,calendar=CAL,fills=RECORD))
    result=[draw(series,i+15501) for i,series in enumerate(x)]
    out=dict(plan=PLAN,inputs=inputs,code=digest(Path(__file__).read_bytes()),cases=result,
             unit='microdollars',both=all(a['passed'] for a in result))
    print(once('Results.json',out))
    for y in result:
        for k,v in y['tests'].items():
            print(y['seed'],k,{key:z for key,z in v.items() if key not in ['rotation_values','variance_x36','mean_x6']})
