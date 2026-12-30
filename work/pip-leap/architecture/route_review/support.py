"""Readiness cross-check and later marks, with no transition into the wallet ledger."""
import sys,datetime,json
from collections import Counter,defaultdict
from fractions import Fraction as F
from statistics import median
import breakout as issue
import review as main
from review import v,ref,n,RUG,MACRO,LIQ,need,HOME,VETO
PLUS='ad744f977f4ea3ce39355f2ed32e25426c5f503b10d37464bee4b9143d9cc1db'
G=('aligned','comparison')
THRESHOLDS={'positive':F(0),'one':F(1,100),'four':F(1,25),'seventeen_half':F(7,40)}
def statistics(changes,total):
    need(0<=len(changes)<=total and all(type(x)is F and x>-1 for x in changes),'mark count')
    count=len(changes)
    def pct(x):return None if x is None else str(x*100)
    out=dict(eligible=total,seen=count,missing=total-count)
    for k,t in THRESHOLDS.items():out[k]=sum(y>t for y in changes)
    out['lower_positive']=pct(F(out['positive'],total) if total else None)
    out['upper_positive']=pct(F(out['positive']+total-count,total) if total else None)
    out['mean']=pct(sum(changes)/count if count else None)
    out['median']=pct(median(changes) if count else None)
    out['omit_best']=pct((sum(changes)-max(changes))/(count-1) if count>=2 else None)
    return out

def numeric(x):return type(x)in (int,float)and ref.isfinite(x)and x>0
def mark(row):
    c=row.coin
    return (numeric(c.observed_at)and 0<=row.at-c.observed_at<=90 and numeric(c.price)
          and ref.usable_time(row))
def inscope(row,latest):
    if not mark(row):return False
    pool=ref.identity(row.coin)
    return len(latest[pool,row.coin.observed_at])==1

def pairs(rows):
    by_market=defaultdict(list)
    known=defaultdict(set)
    conflicted=set()
    from itertools import groupby
    for at,group in groupby(rows,key=lambda r:r.at):
        current=list(group)
        for row in current:
            if not mark(row):continue
            coin=row.coin
            key=ref.identity(coin)
            by_market[key].append(row)
            known[key,coin.observed_at].add(F(str(coin.price)))
        for row in current:
            if mark(row)and not inscope(row,known):conflicted.add((row.cycle,row.coin.mint))
    return by_market,conflicted

def later(row,end,by,conflict):
    if end-row.at<1200:return 'time',None
    if not mark(row):return 'initial',None
    coin=row.coin
    if (row.cycle,coin.mint)in conflict:return 'conflict',None
    for nextrow in by[ref.identity(coin)]:
        if nextrow.at>=row.at+1200:break
        if nextrow.at<row.at+900 or nextrow.cycle<=row.cycle:continue
        t=nextrow.coin.observed_at
        if not row.at+900<=t<row.at+1200 or t<=coin.observed_at:continue
        if (nextrow.cycle,coin.mint)in conflict:return 'conflict',None
        change=F(str(nextrow.coin.price))/F(str(coin.price))-1
        return 'seen',change
    return 'absent',None

def episode(rows,end,universe):
    later_marks=Counter();last={}
    changes=[]
    for row in rows:
        mint=row.coin.mint
        if mint in last and row.at<last[mint]+1800:continue
        last[mint]=row.at
        label,move=later(row,end,*universe)
        later_marks[label]+=1
        if label=='seen':changes.append(move)
    kept=sum(later_marks.values())
    data=statistics(changes,kept-later_marks['time'])
    need(data['seen']==later_marks['seen'],'seen')
    return dict(status=dict(later_marks),kept=kept,skipped=len(rows)-kept,price=data)

def categorize(rows,reasons,warm,end):
    past=defaultdict(list)
    flagged=set()
    cohorts={k:[] for k in G}
    counts={k:defaultdict(v.Counts)for k in G}
    all_factors=Counter()
    all_bits=Counter()
    for row in rows:
        coin=row.coin
        if ref.warning(coin):flagged.add(coin.mint)
        key=ref.identity(coin)if ref.usable_time(row)else None
        prev=[p for p in past[key]if p.at>=row.at-3600]if key else []
        bits,_,factor=ref.signals(row,prev,coin.mint in flagged)
        if key:past[key]=prev+[row]
        all_bits.update({k:int(b)for k,b in bits.items()})
        if not bits['through_holder']:continue
        all_factors[str(factor)]+=1
        g=G[0]if factor>=2 else G[1]
        cohorts[g].append(row)
        what=reasons[row.cycle,coin.mint]|dict(at=row.at)
        outcome=issue.status(row.signals,coin,what)
        def tag(label):counts[g][label].add(outcome,coin.mint)
        tag('all')
        if LIQ in row.signals:tag('liquidity')
        if MACRO in row.signals:tag('risk')
        if {LIQ,MACRO}<=row.signals:tag('both')
        counts[g]['factors'].add(str(factor),coin.mint)
        counts[g]['signals'].add(
            ''.join(str(int(bits[k]))for k in ('smart','volume','strength','depth')),coin.mint)
    need(all_factors==Counter(warm['factors']),'all factors')
    need(all_bits==Counter({k:j for k,j in warm['whole'].items()if k!='reviews'}),'bits')
    output={}
    universe=pairs(rows)
    for g in G:
        members=cohorts[g]
        detail={s:counts[g][s].save()for s in ('all','liquidity','risk','both','factors','signals')}
        output[g]=dict(reviews=len(members),mints=len({q.coin.mint for q in members}),
                        route=detail,episodes=episode(members,end,universe))
    need(output['aligned']['mints']==warm['funnel_mints']['two_plus'],'aligned assets')
    return output

def confirm(out,warm,prior):
    a=warm['whole'].get('through_two_plus',0)
    b=warm['whole'].get('through_holder',0)
    need((a,b-a)==tuple(out[k]['reviews']for k in G),'sample sizes')
    for k in G:
        group=out[k]
        reviews=group['reviews']
        need(0<=group['mints']<=reviews,'mint count')
        fields=group['route']
        for z in ('all','signals','factors'):
            need(issue.csum(fields[z])==reviews,'sums')
        for role in ('risk','liquidity','both'):
            for label,x in fields[role].items():need(x['checks']<=n(fields['all'],label),'role')
        ep=group['episodes']
        need(group['mints']<=ep['kept']<=reviews and ep['skipped']+ep['kept']==reviews,'kept')
        p=ep['price']
        need(p['seen']+p['missing']==p['eligible']==ep['kept']-ep['status'].get('time',0),'horizon')
        need(0<=p['seventeen_half']<=p['four']<=p['one']<=p['positive']<=p['seen'],'distribution')
    counts=prior['counts'].get('permitted',{})
    sums=Counter()
    for k in G:sums.update({k:x['checks']for k,x in out[k]['route']['all'].items()})
    for name,total in sums.items():need(total<=n(counts,name),'upstream')
    return True

def sources():
    return {f:v.digest(HOME/f)for f in ('support.py','test_support.py','Intersection.md','Extra.json')}

def data(label,pin):
    lock=HOME/'Support.json'
    need(v.digest(lock)==pin,'support seal')
    frozen=json.loads(v.read(lock))
    need(frozen['files']==sources() and frozen['at']<v.verify()['study'][1][1],'methods')
    need(v.digest(HOME/'Extra.json')==PLUS,'prior seal')
    need(json.loads(v.read(HOME/'Extra.json'))['files']==issue.inputs(),'prior methods')
    need(main.design()==json.loads(v.read(HOME/'Rules.json'))['files'],'definitions')
    start,end,base,warm=v.ready_for(label,VETO)
    prior=v.ROOT/('saved-'+label+'.json')
    raw=json.loads(v.read(prior))
    interim=HOME/('period-'+label+'.json')
    middle=json.loads(v.read(interim))
    supplement=HOME/('detail-'+label+'.json')
    sub=json.loads(v.read(supplement))
    need(sub['base']==v.digest(interim)and middle['veto']==v.digest(prior)and raw['window_sha']==v.digest(base),'source chain')
    rows,issues,reasons=main.sample(start,end)
    need(v.encode(ref.countrows(rows,start,end))==v.encode(warm['stats']),'readiness')
    need(v.breakdown(rows,reasons)==raw['counts'],'risks')
    need(main.compute(rows,reasons)==middle['groups'],'routes')
    need(issue.summarize(rows,reasons)==sub['counts'],'detail')
    result=categorize(rows,reasons,warm['stats'],end)
    confirm(result,warm['stats'],sub)
    task=dict(input=v.digest(supplement),lock=pin,label=label,groups=result)
    target=HOME/('support-'+label+'.json')
    need(target.resolve()==target,'symbolic output')
    if target.exists():need(v.read(target)==v.encode(task),'prior release')
    else:
        with target.open('xb')as f:f.write(v.encode(task))
    print(v.digest(target))
    for k in G:
        g=result[k]
        print(k,g['reviews'],g['mints'],{z:d['checks']for z,d in g['route']['all'].items()})
        print(g['episodes']['status'],{n:round(float(F(x)),5)if type(x)is str else x for n,x in g['episodes']['price'].items()})

if __name__=='__main__':
    label,seal=sys.argv[1:]
    need(label in ('a','b'),'period')
    data(label,seal)
