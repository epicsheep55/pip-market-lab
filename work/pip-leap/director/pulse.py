"""Independent, read-only arithmetic on explicitly released tick summaries.

The public extract does not prove the source-selection process, quote order,
all counterfactual ballot fields or complete original category membership.
"""
from collections import defaultdict,Counter
import csv
from datetime import datetime
from fractions import Fraction as F
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from statistics import median

D=Path(__file__).resolve().parent
MASK=('MARKET_RISK LIQUIDITY_DATA TURNOVER ACTIVITY DIRECTION RANGE_POSITION '
      'VWAP OVEREXTENSION BEST_BID BEST_ASK CHANGE_5M CHANGE_15M').split()
EPS=F(1,10**9)
TIME_EPS=F(1,1000)
CAP=F(82,100)
WORST=CAP*F(85,100)*F(499,500)
FIRST=('827184ce52d143769f56f0e04abe10087c827cf9c7cd6681ff9c86bf25d77a03',
       '68017b41431972cf586967c7134fbf3c941176a63f7af4f4c5e4e211310c0ab3')


def avg(a):
    a=list(a)
    return sum(a,F(0))/len(a) if a else None


def same(a,b,eps=EPS):
    if a is None and b is None:
        return
    assert a is not None and b is not None and abs(a-b)<=eps,(a,b)


def sign(v):
    return 'positive' if v>0 else ('negative' if v<0 else 'zero')


def timestamp(utc):
    d=datetime.fromisoformat(utc.replace('Z','+00:00'))
    assert d.utcoffset().total_seconds()==0
    return F(int(d.timestamp()))+F(d.microsecond,10**6)


def packet(proof,flags,h):
    assert (sha256(proof).hexdigest(),sha256(flags).hexdigest())==h
    summary=json.loads(proof,parse_float=F)
    rows=list(csv.DictReader(StringIO(flags.decode('utf-8-sig'))))
    return summary,rows


def returns(ask,bid):
    assert ask>0 and bid>0
    return 100*(F(bid)/ask-1),100*(F(bid)*499/(500*ask)-1)


def verify_flags(summary,rows):
    seen=set()
    groups=defaultdict(list)
    states=Counter()
    gross=defaultdict(list)
    net=defaultdict(list)
    veto=0
    missing=0
    masks=Counter()
    for r in rows:
        cat=r['team']
        slot=int(r['start'])-1
        k=slot,cat,r['base'],r['quote']
        assert 0<=slot<summary['slots'] and k not in seen
        seen.add(k)
        mask=tuple(r[name]for name in MASK)
        assert set(mask)<={'YES','NO'} and mask[:2]==('YES','YES')
        assert mask.count('YES')==int(r['yes'])>=10 and r['flag']=='YES'
        masks[''.join('1' if x=='YES'else '0' for x in mask)]+=1
        groups[slot].append(r)
        states[r['status']]+=1
        assert F(r['ask'])>0 and F(r['price'])>0
        lag=timestamp(r['decision_utc'])-timestamp(r['market_utc'])
        assert lag>=-TIME_EPS
        if r['minimum'] and F(r['minimum'])>CAP:
            veto+=1
        if not r['later_bid']:
            assert not r['gross_pct'] and not r['net_pct']
            missing+=1
            continue
        g,n=returns(F(r['ask']),F(r['later_bid']))
        same(g,F(r['gross_pct']))
        same(n,F(r['net_pct']))
        span=timestamp(r['later_market_utc'])-timestamp(r['decision_utc'])
        assert 900-TIME_EPS<=span<=990+TIME_EPS,span
        gross[slot].append(g)
        net[slot].append(n)
    x=summary['by_class']['flags']
    totals=summary['outcomes']['flags']['overall']
    assert len(rows)==x['total']==totals['count']
    assert all(x['states'][s]==v for s,v in states.items())
    assert len(rows)-missing==totals['paired'] and missing==totals['missing']
    assert len(net)==totals['starts']
    assert sum(n>0 for v in net.values()for n in v)==totals['net_positive']
    same(avg(avg(v)for v in gross.values()),totals['gross'])
    same(avg(avg(v)for v in net.values()),totals['net'])
    return groups,dict(count=len(rows),states=states,masks=masks,above=veto,unpriced=missing,
       priced_starts=len(net),equal_start=avg(avg(v)for v in net.values()),
       equal_row=avg(n for v in net.values()for n in v))


def event(row,k,offset):
    x=row[k]
    if x.get('status')!='seen':
        return None
    a=x['at']
    t=x['receipt']
    target=row['decision']+offset
    assert target<=a<=target+90 and a<=t<=target+120 and t-a<=120
    assert x['value']>0
    return x['value']


def verify_selection(row,flags):
    candidate=[f for f in flags if f['base']==row['base'] and f['team']==row['team'] and
               f['quote']==row['quote']]
    assert len(candidate)==1
    y=candidate[0]
    assert row['symbol']==y['base']+y['quote']
    assert row['yes']==int(y['yes'])==max(int(z['yes'])for z in flags)
    same(F(y['ask']),row['ask'])
    same(timestamp(y['decision_utc']),row['decision'],TIME_EPS)
    same(timestamp(y['market_utc']),row['at'],TIME_EPS)
    assert row['decision']>=row['at'] and 0<row['bid']<=row['ask']
    if y['minimum']:
        same(F(y['minimum']),row['minimum'])
    return sum(int(z['yes'])==row['yes'] for z in flags)>1


def verify_timing(summary,groups):
    picks=[r for r in summary['timing_rows']if r.get('symbol')]
    assert len(picks)==len(groups) and set(x['slot']for x in picks)==set(groups)
    stats=summary['timing']['all']
    assert len(picks)==stats['picks']
    ties=[]
    rows=[]
    matrix=Counter()
    all_first=[]
    for row in picks:
        slot=row['slot']
        if verify_selection(row,groups[slot]):
            ties.append(slot+1)
        late=event(row,'delay',60)
        bid=event(row,'sale',900)
        threshold=row['minimum']
        size='unknown'if threshold is None else('above'if threshold>CAP else
              'initial_only' if threshold>WORST else 'within_stress')
        assert size==row['size']
        if bid is None:
            assert row.get('difference') is None
            continue
        gross,first=returns(row['ask'],bid)
        same(first,row['original']['net'])
        same(gross,row['original']['gross'])
        all_first.append(first)
        same(row['original_span'],row['sale']['at']-row['at'],TIME_EPS)
        if late is None:
            assert row.get('difference') is None
            continue
        gross,second=returns(late,bid)
        same(second,row['delayed']['net'])
        same(gross,row['delayed']['gross'])
        same(row['delayed_span'],row['sale']['at']-row['delay']['at'],TIME_EPS)
        diff=second-first
        same(diff,row['difference'])
        assert sign(diff)==sign(row['ask']-late)
        matrix[sign(first)+'_to_'+sign(second)]+=1
        rows.append(dict(start=slot+1,asset=row['base'],team=row['team'],
                  first=first,later=second,difference=diff,lag=row['delay']['at']-row['at'],
                  actual_sale_age=row['sale']['at']-row['decision']))
    assert len(rows)==stats['matched']
    assert all(matrix[k]==v for k,v in stats['matrix'].items())
    for field in ('all_original','first','later','difference'):
        values=all_first if field=='all_original'else [x[field]for x in rows]
        stat=stats[field]
        assert len(values)==stat['n'] and sum(v>0 for v in values)==stat['positive']
        assert sum(v==0 for v in values)==stat['ties']
        same(avg(values),stat['mean'])
    dh=[z['difference']for z in rows]
    same(median(dh)if dh else None,stats['median'])
    without={}
    for x in summary['timing']['excluding']:
        without[x]=avg(z['difference'] for z in rows if z['asset']!=x)
        same(without[x],summary['timing']['excluding'][x]['mean'])
    return dict(selected=len(picks),matched=len(rows),ask_age_seconds=[v['lag']for v in rows],
                unresolved_turnover_tie_slots=ties,without_asset=without,
                observed_difference=avg(dh),transitions=matrix,rows=rows)


def check(proof,flags,hashes):
    report,rows=packet(proof,flags,hashes)
    g,a=verify_flags(report,rows)
    b=verify_timing(report,g)
    return dict(slots=report['slots'],flags=a,timing=b,
          limits='Published decimal records only. A highest-score tie cannot be resolved from flag rows lacking competitor turnover. No independent reconstruction of hidden votes, first valid receipt, spread decomposition or intrawindow prices.')


def emit(proof,flags,hashes):
    result=check(proof,flags,hashes)
    result['source']=hashes
    dest=D/f"pulse-{result['slots']:02d}.json"
    data=(json.dumps(result,indent=2,default=lambda x:round(float(x),12))+'\n').encode()
    if dest.exists():
        assert data==dest.read_bytes()
    else:
        with dest.open('xb') as f:
            f.write(data)
    print(dest.name,sha256(data).hexdigest())
    print(data.decode()[:1800])


if __name__=='__main__':
    d=D.parent/'architecture'/'handoffs'
    emit((d/'tick-01.json').read_bytes(),(d/'flags-01.csv').read_bytes(),FIRST)
