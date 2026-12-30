"""Post-result arithmetic audit and attribution. Reads only the sealed director ledgers."""
from pathlib import Path
from fractions import Fraction as Q
from hashlib import sha256
from collections import Counter
from itertools import groupby
import json
D=Path(__file__).resolve().parent
RESULT='be70408f8f53e64c8b55c64d36850d0d9e64e9046fbf5b01575612915baa5aa9'
U=100000
P=723662
fee=306450000
locked=9327265425
rt=2*fee
factors={'primary':Q(998,1000)**2,'stress':Q(995,1000)**2,
         'forward':Q('0.9680325452380952'),'raw':Q(1)}
def need(x,label):
    if not x:raise AssertionError(label)
def read(name,h):
    data=(D/name).read_bytes()
    need(sha256(data).hexdigest()==h,'digest')
    return json.loads(data)
def entered(r):
    a=r['anchor']
    return next((d for d,c in enumerate(r['closes']) if d>0 and
                 Q(723662*a,c)*Q(998,1000)**2>=823064),None)
def audit(r):
    need(r['day']==entered(r),'first threshold')
    need(r['closes'][0]==r['anchor'],'anchor')
    for mode,f in factors.items():
        cost=0 if mode=='raw' else rt+locked
        outlay=0 if mode=='raw' else fee+locked
        for d,s in enumerate(r['sales'][mode]):
            hour,kind,y,q,o,minute=s
            x=r['opens'][d]
            mark=lambda price:int(Q(P*price,x)*f)
            stopped=lambda price:(U*mark(price)-(cost-outlay))*20<=(P*U+outlay)*17
            need(24*d+2<=hour<=719 and 0<=minute<60,'clock')
            need(mark(y)==q and r['gains'][mode][d]==(q-P)*U-cost,'proceeds')
            if hour==719:
                need(y==o and kind==('terminal_gap'if stopped(o)else 'terminal'),'terminal')
            else:
                need(stopped(y) and y<=o and kind==('gap'if stopped(o)else 'low'),'stop')
            if mode=='primary':
                need(r['gains']['locked_at_par'][d]==(q-P)*U-rt,'deposit mark')
                need(r['gains']['gap_open'][d]==((mark(o) if kind=='gap' else q)-P)*U-cost,'gap mark')
def parts(r,d):
    if d is None:return [0]*5
    x=r['opens'][d]
    y=r['sales']['primary'][d][2]
    same=(P*y//x-P)*U
    raw=r['gains']['raw'][d]
    sale=(r['sales']['primary'][d][3]-P)*U
    out=[raw,same-raw,sale-same,-rt,-locked]
    need(sum(out)==r['gains']['primary'][d],'attribution')
    return out

def group(rows,table):
    need(len(rows)==108,'support conditional')
    for r in rows:
        audit(r)
    sums={name:[Q(0)]*5 for name in ('cash','immediate','permuted','active_permuted')}
    counts=Counter()
    for r in rows:
        d=r['day']
        own=parts(r,d)
        if d is not None:
            counts['triggers']+=1
            hour=r['sales']['primary'][d][0]
            if hour<719:counts['stopped']+=1
            if hour<r['sales']['raw'][d][0]:counts['earlier_exit']+=1
            if r['still_below'] is False:counts['entry_missed']+=1
            if hour==24*d+2:counts['first_hour']+=1
            if hour<24*d+26:counts['under_a_day']+=1
            regained=[i for i,c in enumerate(r['closes']) if i>d and c>=r['anchor']]
            if regained:
                counts['later_daily_close_regained_anchor']+=1
                if hour<24*regained[0]:
                    counts['stopped_prior_to_first_recovery_hour']+=1
                elif hour==24*regained[0]:
                    counts['same_hour_as_first_recovery']+=1
        peers=[p['day']for p in rows if (r['symbol'],r['block']//9)==(p['symbol'],p['block']//9)]
        options={'cash':[None],'immediate':[0],'permuted':peers,
                 'active_permuted':([t for t in peers if t is not None] if d is not None else [None])}
        for k,times in options.items():
            compare=list(zip(*(parts(r,t)for t in times),strict=True))
            for i in range(5):
                sums[k][i]+=Q(own[i]*len(times)-sum(compare[i]),len(times)*U*len(rows))
    for k,v in sums.items():
        need(sum(v)==Q(table['whole']['primary']['delta_mean'][k]),'reference comparison')
        if k.endswith('permuted'):
            need(v[-1]==v[-2]==0,'fixed costs do not cancel')
    print(counts)
    for k,v in sums.items():print(k,[round(float(z),6)for z in v],round(float(sum(v)),6))
    return dict(counts=counts,per_example_delta=sums)

if __name__=='__main__':
    result=read('cost-results.json',RESULT)
    out={'source':RESULT,'columns':['raw','exit_timing_at_raw_prices','proportional_at_primary_marks','fixed_charges','locks'],'panels':{}}
    for name,panel in result['panels'].items():
        print(name)
        rows=read('cost-'+name+'.json',panel['ledger'])['rows']
        out['panels'][name]=group(rows,panel)
    data=(json.dumps(out,indent=2,default=str)+'\n').encode()
    path=D/'cost-attribution.json'
    if path.exists():need(path.read_bytes()==data,'prior audit')
    else:
        with path.open('xb')as f:f.write(data)
    print(sha256(data).hexdigest())
