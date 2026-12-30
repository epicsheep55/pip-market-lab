"""Independent PIP-146 review. File-only operation using original sealed inputs."""
from collections import Counter
from datetime import datetime, timezone
from fractions import Fraction
from hashlib import sha256
from itertools import groupby
import json
from math import isfinite
from pathlib import Path
from struct import Struct
import sys


HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
SPEC='4888c43eb6f90986e4d77527ac735a5c97e9541426a4f352bb678d966c7de9c8'
PROTOCOL='a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0'
RECEIPT='d5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e'
BAR=Struct('<7d')
HOUR=3600
P=620000
OPENING=8000000
PHASES=('validation','later')
HORIZONS=[24,12,24,12,48,12,24,24,12,96,24,24]
SCHEDULE={'majors':['2025-08','2026-02','2026-08'],'solana':['2025-12','2026-06','2026-12']}
MONEY_LABELS=('retained','below')
LABELS=(*MONEY_LABELS,'undersized','unavailable')


def check(valid,msg):
    if not valid:
        raise ValueError(msg)


def checksum(path):
    return sha256(path.read_bytes()).hexdigest()


def file(path,want):
    check(path.is_file() and path==path.resolve(),'unexpected input path')
    raw=path.read_bytes()
    check(sha256(raw).hexdigest()==want,'hash mismatch: '+path.name)
    return raw


def pairs(items):
    obj=dict(items)
    check(len(obj)==len(items),'duplicate key')
    return obj


def parsed(path,want):
    return json.loads(file(path,want),object_pairs_hook=pairs)


def write_once(name,value):
    data=(json.dumps(value,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')
    target=HERE/name
    if not target.exists():
        with target.open('xb') as h:
            h.write(data)
    check(target.read_bytes()==data,'reproduction differs '+name)
    return sha256(data).hexdigest()


def month(ts):
    return datetime.fromtimestamp(ts,timezone.utc).strftime('%Y-%m')


def when(ym):
    return int(datetime.fromisoformat(ym+'-01').replace(tzinfo=timezone.utc).timestamp())


class Grid:
    def __init__(self,info,blob):
        self.begin=info['start']
        self.length=info['hours']
        self.names=info['symbols']
        check(info['bar']=='open high low close quote count takerQuote','schema')
        check(self.begin+self.length*HOUR==info['end'],'date limits')
        check(len(self.names)==len(set(self.names))==7,'roster')
        check(len(blob)==BAR.size*self.length*len(self.names),'hour count')
        self.blob=blob

    def historical(self,symbol,decision,n):
        high,remainder=divmod(decision-self.begin,HOUR)
        check(remainder==0 and decision%(6*HOUR)==0 and symbol in self.names,'clock')
        if high<n or high>self.length:
            return None
        pos=self.names.index(symbol)*self.length+high
        # End exclusive. No decision-hour price can enter this slice.
        return BAR.iter_unpack(memoryview(self.blob)[(pos-n)*BAR.size:pos*BAR.size])


def supports(a,b):
    # For each move test the first payable integer strictly above both fixed fees.
    # This differs from comparing a floating-point return to a rounded percentage.
    start,end=Fraction(str(a)),Fraction(str(b))
    return P*998**2*(start+abs(start-end)) >= 626201*1000**2*start


def classify(source,horizon,decision,symbol,size):
    if size!=P:
        return 'undersized'
    bars=source.historical(symbol,decision,7*horizon+1)
    if bars is None:
        return 'unavailable'
    anchors=[]
    count=0
    for j,row in enumerate(bars):
        if any(not isfinite(n) or n<=0 for n in row[:6]):
            return 'unavailable'
        if j%horizon==0:
            anchors.append(row[0])
        count+=1
    if count!=7*horizon+1:
        return 'unavailable'
    check(len(anchors)==8,'anchor count')
    # The fourth order statistic clears the hurdle iff at least four moves clear it.
    positives=sum(supports(anchors[k],anchors[k+1]) for k in range(7))
    return 'retained' if positives>=4 else 'below'


def inputs():
    file(HERE.parent/'Plan.md',SPEC)
    cfg=parsed(LAB/'protocol.json',PROTOCOL)['data']
    receipt=parsed(LAB/'run01/receipt.json',RECEIPT)
    check(cfg['hours']==HORIZONS and receipt['plan']==PROTOCOL,'wrong study')
    check(cfg['scenarios'][:2]==[['standard',20,3100],['stress',50,6200]],'costs')
    file(LAB/'run01/outcomes.json',receipt['digest'])
    grids={}
    for name,bounds in SCHEDULE.items():
        check(cfg['periods'][name][1:]==bounds,'fixed periods')
        proof=cfg['sources'][name]
        info=parsed(LAB/'inputs'/(name+'.json'),proof['json'])
        check(info['group']==name and info['sha']==proof['bin'],'source link')
        grids[name]=Grid(info,file(LAB/'inputs'/(name+'.bin'),proof['bin']))
        file(LAB/'inputs'/(name+'.jsonl'),proof['jsonl'])
    accounts={}
    for item in receipt['records']:
        i=item['worker']
        report=parsed(LAB/'run01'/f'arm-{i:02d}.json',item['sha'])
        check(1<=i<=12 and report['arm']==i and report['plan']==PROTOCOL,'arm link')
        for basket,book in report['books'].items():
            check(book['id']==i and book['duration']==HORIZONS[i-1],'holding period')
            for period in PHASES:
                key=f'{basket}/{i:02d}/{period}'
                check(key not in accounts,'duplicate account')
                rows=[r for r in book['outcomes'] if r['phase']==period]
                std,=[r for r in rows if r['scenario']=='standard']
                stress,=[r for r in rows if r['scenario']=='stress']
                for r in (std,stress):
                    check(r['id']==i and r['group']==basket,'wrong book')
                    j=PHASES.index(period)
                    check([r['start'],r['end']]==SCHEDULE[basket][j:j+2],'bad period')
                accounts[key]=(HORIZONS[i-1],grids[basket],std,stress)
    check(len(accounts)==48,'wrong path count')
    return accounts


def classify_path(h,grid,row):
    statuses=[]
    for t in row['trades']:
        statuses.append(classify(grid,h,t[0],t[1],t[5]))
    gap=row['unresolved']
    if gap is not None:
        statuses.append(classify(grid,h,gap['decision'],gap['asset'],gap['size']))
    settled=statuses[:len(row['trades'])]
    counts=Counter(settled)
    check(sum(counts.values())==row['n'],'coverage')
    return statuses,dict(original_sales=len(settled),**{k:counts[k] for k in LABELS},
                         unresolved=gap is not None,unresolved_decision=statuses[-1] if gap else None)


def fits(cash,size,fee):
    return (420000<=size<=P and size%10000==0 and 10*(size+2*fee)<=cash and size+2*fee<=820000)


def verify_original(h,row):
    fee=row['fee']
    check((row['bps'],fee)==((20,3100) if row['scenario']=='standard' else (50,6200)),'scenario')
    settled=OPENING
    first,end=when(row['start']),when(row['end'])
    last=first-1
    for t in row['trades']:
        decision,name,buy,sell,why,size,_,net,cash=t
        check(all(type(v) is int for v in (decision,buy,sell,size,net,cash)),'integer fields')
        check(decision%(6*HOUR)==0 and last<decision and decision+HOUR==buy,'timing')
        check(buy+h*HOUR<end and sell%HOUR==0,'end of window')
        check((why=='time' and buy+h*HOUR==sell) or
              (why=='stop' and buy<=sell<buy+h*HOUR),'bad sale')
        check(fits(settled,size,fee) and settled+net==cash,'cash path')
        settled=cash
        last=sell
    gap=row['unresolved']
    if gap is not None:
        check(last<gap['decision'] and gap['decision']+HOUR==gap['entry'] and
              gap['entry']<=gap['unknown']<=gap['entry']+h*HOUR<end and
              fits(settled,gap['size'],fee),'missing sale')
    check(len(row['trades'])==row['n'] and row['closed_net']==settled-OPENING,'settled total')
    check(row['net']==(settled-OPENING if gap is None else None),'net or gap')


def pair(q):
    return [q.numerator,q.denominator]


def grouping(rows):
    """Expectation from the inclusion probability of each trade in its group."""
    def cell(t):
        return (t[0][1],month(t[0][0]))
    expected=Fraction(0)
    tally=Counter()
    for _,members in groupby(sorted(rows,key=cell),cell):
        subset=list(members)
        n=sum(flag for _,flag in subset)
        N=len(subset)
        tally['all' if n==N else 'none' if n==0 else 'mixed']+=1
        expected+=sum((Fraction(n,N)*trade[7] for trade,_ in subset),Fraction(0))
    base=sum(t[7] for t,_ in rows)
    flat=Fraction(base*sum(keep for _,keep in rows),len(rows)) if rows else Fraction(0)
    return expected,flat,base,tally


def score(account,mask,counts):
    h,_,row,stress=account
    verify_original(h,row)
    verify_original(h,stress)
    gap=counts['unresolved']
    pairs=list(zip(row['trades'],mask[:len(row['trades'])],strict=True))
    kept=[t for t,why in pairs if why=='retained']
    usable=[(t,why=='retained') for t,why in pairs if why in MONEY_LABELS]
    expected,flat,base,groups=grouping(usable)
    standard=stress_cash=OPENING
    unfunded=stress_unfunded=unmatched=0
    movements=[]
    for t in kept:
        if not fits(standard,P,3100):
            unfunded+=1
        standard+=t[7]
        movements.append(t[7])
        matches=[s for s in stress['trades'] if t[:6]==s[:6]]
        check(len(matches)<=1,'ambiguous stress')
        if not matches:
            unmatched+=1
        elif not unmatched:
            if not fits(stress_cash,P,6200):
                stress_unfunded+=1
            stress_cash+=matches[0][7]
    if counts['unresolved_decision']=='retained':
        unfunded+=int(not fits(standard,P,3100))
    known=not gap and not unfunded
    net=standard-OPENING if known else None
    high=stress_cash-OPENING if not gap and not unmatched and not stress_unfunded else None
    largest=max([0]+movements)
    without=net-largest if known else None
    controls=[0,row['net'],row['hold_sol'],base,expected,flat]
    compare=known and all(q is not None and net>q for q in controls)
    eligible=bool(compare and not counts['unavailable'] and groups['mixed']>0 and
                  without>0 and high is not None and high>0 and
                  (row['phase']=='validation' or len(kept)>=100))
    assert len(kept)==counts['retained']
    return dict(**counts,net=net,usable_net=base if not gap else None,
                original=row['net'],hold_sol=row['hold_sol'],without_best=without,
                stress=high,stress_unmatched=unmatched,affordable=not unfunded,
                stress_affordable=None if unmatched else not stress_unfunded,
                groups=sum(groups.values()),mixed=groups['mixed'],all_kept=groups['all'],
                all_skipped=groups['none'],random=pair(expected) if not gap else None,
                unstratified=pair(flat) if not gap else None,retained_100=len(kept)>=100,
                kept_negative=sum(p<0 for p in movements),
                skipped_negative=sum(why!='retained' and t[7]<0 for t,why in pairs),
                skipped_negative_usable=sum(t[7]<0 and not included for t,included in usable),
                positive=sum(p>0 for p in movements),strongest=largest if known else None,
                eligible=eligible,beaten_all_controls=bool(compare),
                kept_symbols=dict(Counter(t[1] for t in kept)))


def main():
    check(sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and
          sys.dont_write_bytecode and __debug__,'use Python 3.12 -B -I -S')
    seal=json.loads((HERE/'Seal.json').read_bytes())
    for f,sha in seal.items():
        file(HERE/f,sha)
    paths=inputs()
    masks={}
    counts={}
    for key,(h,grid,row,_) in paths.items():
        masks[key],counts[key]=classify_path(h,grid,row)
    print('masks',write_once('Masks.json',masks))
    print('coverage',write_once('Coverage.json',counts))
    if sys.argv[1:]==['coverage']:
        return
    check(sys.argv[1:]==['totals'],'choose coverage or totals')
    results={k:score(v,masks[k],counts[k]) for k,v in paths.items()}
    print('totals',write_once('Totals.json',results))
    for f,sha in seal.items():
        file(HERE/f,sha)
    check(len(inputs())==48,'input integrity on repeat')


if __name__=='__main__':
    main()
