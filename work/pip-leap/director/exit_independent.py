"""Independent sale sensitivity. Read only authorized, closed A files. All monetary values in micro-USDC."""
import json,hashlib,statistics
from fractions import Fraction as F
from pathlib import Path
D=Path(__file__).resolve().parent
A=D.parents[1]/'pip-forward-lab'
LOCK='713be91c9e216e2ad301745edb15a076308fd8e2d84a89f91bb1989833717e82'
FEE=F(6129,2)
RENT=F(6129,100000)
BASE=F("0.9680325452380952")

def verified(file,sha):
    raw=file.read_bytes()
    assert hashlib.sha256(raw).hexdigest()==sha
    return json.loads(raw,parse_float=F)

def simulate(principal,lock,bars,method,haircut=False):
    assert len(bars) in {3,12} and method in {'legacy','mark','staged'}
    opening=bars[0][1]
    def value(p):
        return F(p)*principal/opening
    def sale(p,num):
        return int(value(p)*num*BASE*(F(99,100) if haircut else 1)/4)
    basis=F(principal)+lock*RENT+FEE
    staged=method=='staged'
    def stop(p):
        measure=sale(p,4)-FEE if method=='legacy' else value(p)
        if 20*measure<=17*basis:
            return 'hard'
        if staged and remain<4 and p*10<=peak*9:
            return 'trail'
    remain=4
    pending=False
    rejected=0
    peak=opening
    paid=[]
    def sell(p,num,phase,at_open=False):
        nonlocal remain
        paid.append([at if at_open else at+300,phase,num,sale(p,num)])
        remain-=num
    for i,(at,o,h,l,c,*rest) in enumerate(bars):
        assert 0<l<=min(o,c)<=max(o,c)<=h
        if pending:
            pending=False
            action=stop(o)
            if action:
                sell(o,remain,action,True)
                break
            num=remain//2
            factor=F(6 if remain==4 else 7,5)
            if value(o)>=factor*basis and 4*(sale(o,num)-FEE)>=factor*num*basis:
                sell(o,num,'first' if remain==4 else 'second',True)
                peak=max(o,peak)
            else:
                rejected+=1
        action=stop(l)
        if action:
            sell(l,remain,action)
            break
        if i==len(bars)-1:
            sell(c,remain,'time')
            break
        if staged:
            peak=max(peak,c)
            pending=remain>=2 and 5*value(c)>=(6 if remain==4 else 7)*basis
    assert remain==0 and sum(row[2] for row in paid)==4
    amt=sum(p[3] for p in paid)
    return dict(net=amt-basis-FEE*len(paid),raw=amt,events=paid,rechecks=rejected,
        first=int(len(paid)>1),second=int(len(paid)>2),exit=paid[-1][1],end=paid[-1][0],
        ideal=sale(max(row[2] for row in bars),4)-basis-FEE,
        no_deposit=sale(max(row[2] for row in bars),4)-basis-FEE+lock*RENT)

def run():
    seal=verified(D.parent/'architecture'/'exit_lab'/'Frozen.json',LOCK)
    plan=D.parent/'architecture'/'exit_lab'/'Design.md'
    assert hashlib.sha256(plan.read_bytes()).hexdigest()==seal['files']['Design.md']
    original=verified(A/'prices-a.json',seal['forward']['prices-a.json'])
    streams={}
    for name,stamp in original['sources'].items():
        assert name in {'aJOB','aFreenet','aTAPP','aSOLC'}
        key=name[1:]
        data=verified(A/'a'/(key+'.json'),stamp['sha256'])
        assert data['block']=='a' and data['symbol']==key and data['cut']==original['until']
        bars=data['data']['bars']
        assert len(bars)==stamp['n'] and stamp['status']=='ok'
        assert len({b[0] for b in bars})==len(bars)
        streams[key]={bar[0]:bar for bar in bars}
    picks={r['at']:r['pick'] for r in original['rows']}
    result={}
    for log in original['ledgers']:
        if log['stress'] or log['rule']=='cash':
            continue
        key=log['rule']+('-existing' if log['existing'] else '-new')
        result[key]=ledger=[]
        assert not log['lead'] and len(log['trades'])==log['exits']
        for trade in log['trades']:
            a=trade['asset']
            j=trade['start']
            assert j==trade['at']+300 and picks[j-300][log['rule']]==a
            stake=trade['amount_in']
            bond=trade['locked']
            assert stake+bond*RENT+FEE<=820000
            sample=[streams[a].get(j+300*t) if j+300*t<original['until'] else None for t in range(12)]
            before=simulate(stake,bond,sample[:3],'legacy')
            assert (before['raw'],before['end'],before['exit'])==(trade['amount_out'],trade['end'],'hard' if trade['exit']=='stop' else trade['exit']),(key,j,before,trade)
            assert abs(before['net']-trade['net']*10**6)<F(1,100000)
            row={'asset':a,'start':j,'amount_in':stake,'bond':bond,'old':before}
            ledger.append(row)
            if None in sample:
                row['excluded']='time' if j+3600>original['until'] else 'absent'
                continue
            for stress in (False,True):
                k='adverse' if stress else 'base'
                row[k]={'short':simulate(stake,bond,sample[:3],'legacy',stress)}
                for mode in ['legacy','mark','staged']:
                    row[k][mode]=simulate(stake,bond,sample,mode,stress)
    return result

def summary(x):
    for key,ledger in x.items():
        cohort=[r for r in ledger if 'excluded' not in r]
        print(key,len(ledger),len(cohort),[q['start'] for q in ledger if 'excluded' in q])
        if cohort:
            for k in ['base','adverse']:
                a=[r[k]['staged'] for r in cohort]
                diff=[r[k]['staged']['net']-r[k]['short']['net'] for r in cohort]
                print(k,'total short,legacy,mark,staged',[float(sum(r[k][m]['net'] for r in cohort)) for m in ['short','legacy','mark','staged']], 'diff mean',float(statistics.mean(diff)),'without best',float((sum(diff)-max(diff))/(len(diff)-1)) if len(diff)>1 else None,'paid/rejected/hard/trail/wins/positive-ceiling',sum(r['first'] for r in a),sum(r['rechecks'] for r in a),sum(r['exit']=='hard' for r in a),sum(r['exit']=='trail' for r in a),sum(r['net']>0 for r in a),sum(r['ideal']>0 for r in a))

if __name__=='__main__':
    summary(run())
