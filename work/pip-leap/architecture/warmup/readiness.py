"""Historical evidence counts for the public reference feed. No clients and no trading objects."""
from pathlib import Path
from collections import Counter,defaultdict
from statistics import median
from math import sqrt,isfinite
from decimal import Decimal
from dataclasses import dataclass
from hashlib import sha256
from datetime import datetime,timezone
import sys,json
HOME=Path(__file__).resolve().parent
APP=HOME.parents[2]/'pip-marks'
sys.path.insert(0,str(APP))
from agents.strength import identity,warning,ORIGINAL
from agents.common import fresh,number
from agents.market import entry_signal,ENTRY_READY
from core.models import Candidate
from core.storage import fingerprint
from core.voting_engine import tally
LOCK='91d95a8515606a15cac945c5730db6757648fbaef44c82031f178eade0021be1'
def need(ok,msg):
    if not ok:raise ValueError(msg)
def read(path):
    need(path.resolve()==path and path.is_file(),'input')
    return path.read_bytes()
def digest(path):return sha256(read(path)).hexdigest()
def design():
    p=HOME/'study.json'
    need(digest(p)==LOCK,'plan')
    doc=json.loads(read(p))
    need(digest(HOME/'Readiness.md')==doc['rules'],'method')
    for name,s in doc['app'].items():
        need(digest(APP/name)==s,'code')
    return doc
@dataclass(frozen=True)
class Row:
    at:float
    cycle:int
    coin:Candidate
    signals:frozenset
def validate_row(r):
    if r.get('reference_only')is not True or r.get('roster')!=ORIGINAL:return 'other'
    if r.get('approved')is not False or r.get('entered')is not False or r.get('faults')!=[]:return 'state'
    try:
        e=r['evidence']
        if type(e)is not dict or fingerprint(e)!=r['evidence_hash']:return 'checksum'
        c=Candidate(**e)
        if c.source!='live' or not c.mint or not isinstance(c.mint,str)or (c.mint,c.price,c.symbol)!=(r['mint'],r['price'],r['symbol']):return 'identity'
        if type(r['cycle'])is not int or r['cycle']<1:return 'cycle'
        if type(r['votes'])is not list or type(r['yes'])is not int:return 'ballot'
        a=tally(r['votes'])
        if a.faults or a.yes!=r['yes'] or list(a.vetoes)!=r['vetoes'] or a.approved:return 'ballot'
        roles=frozenset(x['agent'] for x in a.votes if x['vote']=='YES')
        if roles&{'POSITION_SIZER','SNIPER_EXEC','EXIT_MANAGER'}:return 'wallet role'
        return Row(r['at'],r['cycle'],c,roles)
    except (AttributeError,KeyError,TypeError,ValueError,OverflowError,ArithmeticError):
        return 'malformed'
def selection(feed,begin,end):
    issues=Counter();ids=Counter();batch=[]
    for r in feed:
        if type(r)is not dict:issues['file_issues']+=1;continue
        at=r.get('at')
        if not (number(at)and r.get('mode')=='live'and r.get('source')=='live'and r.get('event')in ('skip','approval')):continue
        if not begin<=at<end:continue
        issues['candidate_records']+=1
        u=validate_row(r)
        if type(u)is str:
            issues[u]+=1;continue
        key=(u.cycle,u.coin.mint)
        ids[key]+=1;batch.append(u)
    out=[]
    for u in batch:
        if ids[u.cycle,u.coin.mint]!=1:issues['duplicate']+=1;continue
        out.append(u)
    out.sort(key=lambda x:(x.at,x.cycle,x.coin.mint))
    return out,dict(issues)
def usable_time(x):
    return all(type(q)is str and 0<len(q)<=128 for q in identity(x.coin))
def market(c,now):
    return (fresh(c.macro_at,now,600)and number(c.btc_change_pct,-100,1000)and number(c.sol_change_pct,-100,1000)
        and number(c.volatility_pct,0,1000)and c.btc_change_pct>-6 and c.sol_change_pct>-10 and c.volatility_pct<20)
def check_prices(by,end):
    if not by:return 'missing'
    pairs=[(mid,start)for mid in by if 300<=end-mid<=600
           for start in by if 300<=mid-start<=600]
    if not pairs:return 'spacing'
    middle,start=max(pairs)
    values=[by[t][0]for t in (start,middle,end)]
    if not all(number(x,1e-20,1e16)for x in values):return 'incomplete'
    a,b,c=[Decimal(str(x))for x in values]
    return 'met'if a<b<c and Decimal('1.01')*a<=c<=Decimal('1.12')*a else 'outside'
def check_depth(by):
    if not by:return 'missing'
    if not all(number(v,1e-20,1e16)for row in by.values()for v in row):return 'incomplete'
    p0,d0=by[min(by)]
    return 'met'if min(d/d0*sqrt(p0/p)for p,d in by.values())>=.95 else 'outside'
def check_holders(by):
    if not by:return 'missing'
    for top,big,*test in by.values():
        if any(a is False for a in test):return 'authority'
        if not all(a is True for a in test) or not number(top,1e-12,100) or not number(big,1e-12,top):
            return 'incomplete'
    base=by[min(by)];latest=by[max(by)]
    change=[Decimal(str(y))-Decimal(str(x))for x,y in zip(base[:2],latest[:2])]
    return 'met'if change[0]<=Decimal('.50')and change[1]<=Decimal('.25')else 'outside'
def series(curr,rows,audits):
    c=curr.coin;reference=c.audit_at if audits else c.observed_at
    marks={}
    for x in rows:
        a=x.coin
        stamp=a.audit_at if audits else a.observed_at
        if not fresh(stamp,x.at,120)or not fresh(stamp,reference,3600):continue
        batch=((a.top10_pct,a.largest_pct,a.mint_disabled,a.freeze_disabled,a.contract_safe)
               if audits else (a.price,a.liquidity_usd))
        if stamp in marks and (marks[stamp]!=batch or any(type(u)is not type(v) for u,v in zip(marks[stamp],batch))):
            return {},'conflict'
        marks[stamp]=batch
    if len(marks)<3:return {},'too few'
    if reference not in marks or reference-min(marks)<600:return {},'too close'
    return marks,None
def signals(row,previous,hit):
    c=row.coin
    invalid='';price=depth=holders='missing'
    if not usable_time(row):invalid='no pool'
    elif not fresh(c.observed_at,row.at,90)or not fresh(c.audit_at,row.at,120):invalid='stale'
    elif any(x.cycle>=row.cycle or x.at>=row.at for x in previous):invalid='order'
    if invalid:
        price=depth=holders=invalid
    else:
        rows=previous+[row]
        p,missing=series(row,rows,False)
        h,incomplete=series(row,rows,True)
        price=missing or check_prices(p,c.observed_at)
        depth=missing or check_depth(p)
        holders=incomplete or check_holders(h)
    try:chart=entry_signal(c)[0]==ENTRY_READY
    except (TypeError,IndexError,ArithmeticError,ValueError):chart=False
    r=row.signals
    bits=dict(rug='RUG_GUARD'in r,migrated='MIGRATION'in r,macro=market(c,row.at),chart=chart,
       holder=holders=='met'and not hit,smart='WHALE_TRACKER'in r,volume='VOLUME_ANALYST'in r,
       strength=price=='met',depth=depth=='met',
       holder_data=holders in ('met','outside'),warning=hit,dimensions=usable_time(row))
    optional=sum(bits[k]for k in ('smart','volume','strength','depth'))
    bits['two_plus']=optional>=2
    path=[]
    for k in ORDER:
        path.append(bits[k]);bits['through_'+k]=all(path)
    return bits,dict(holders=holders,price=price,depth=depth),optional
ORDER=('rug','migrated','macro','chart','holder','two_plus')
def countrows(rows,begin,end):
    track=defaultdict(list);start={};first={};warning_set=set();people=set()
    output={'whole':Counter(),'last_hour':Counter()}
    reasons={k:Counter()for k in ('holders','price','depth')}
    distinct={k:set()for k in ORDER}
    by_factor=Counter();signature=Counter();near=Counter();stage=Counter()
    for row in rows:
        c=row.coin;people.add(c.mint)
        if warning(c):warning_set.add(c.mint)
        pool=identity(c) if usable_time(row) else None
        if pool is not None:
            start.setdefault(pool,row.at)
            seen=[z for z in track[pool] if row.at-z.at<=3600]
        else:seen=[]
        bits,why,num=signals(row,seen,c.mint in warning_set)
        if pool is not None:
            track[pool]=seen+[row]
            if bits['holder_data']:first.setdefault(pool,row.at-start[pool])
        for chunk in ('whole','last_hour'):
            if chunk=='last_hour' and row.at<end-3600:continue
            out=output[chunk];out['reviews']+=1
            out.update({k:int(v) for k,v in bits.items()})
        for k,v in why.items():reasons[k][v]+=1
        for k in ORDER:
            if bits['through_'+k]:distinct[k].add(c.mint)
        misses=[k for k in ORDER if not bits[k]]
        near[misses[0] if len(misses)==1 else ('several' if misses else 'none')]+=1
        if bits['through_chart']:
            stage['issuer warning'if bits['warning']else why['holders']]+=1
        if bits['through_holder']:
            by_factor[str(num)]+=1
            sig=sum((1<<j)for j,k in enumerate(('smart','volume','strength','depth'))if bits[k])
            signature[str(sig)]+=1
    check=output['whole']
    need(sum(by_factor.values())==check['through_holder']and sum(by_factor[str(j)]for j in range(2,5))==check['through_two_plus'],'math')
    def times(x):
        if not x:return None
        y=sorted(x)
        return [round(v,2)for v in (min(y),median(y),max(y))]
    return dict(mints=len(people),pools=len(start),hours=(end-begin)/3600,
       eligible_pools=len(first),timing_seconds=times(first.values()),retained_seconds=times([z.at-begin for z in rows]),
       gap_reasons={k:dict(v)for k,v in reasons.items()},funnel_mints={k:len(v) for k,v in distinct.items()},
       isolated=dict(near),after_chart=dict(stage),factors=dict(by_factor),signature=dict(signature),whole=dict(check),last_hour=dict(output['last_hour']))
def evaluate(feed,start,stop):
    rows,errors=selection(feed,start,stop)
    return dict(stats=countrows(rows,start,stop),issues=errors,begin=start,end=stop)

def source():
    from dashboard.observations import _segment,_unique,_MAX_LINE
    live=HOME.parents[3]/'outputs/crypto_consensus/runtime/mainnet'
    need((live/'DISARM').is_file()and (live/'DISARM').resolve()==live/'DISARM','app state')
    for suffix in ('.3','.2','.1',''):
        path=live/('decisions'+suffix+'.jsonl')
        try:data,cut=_segment(path)
        except FileNotFoundError:continue
        if cut:yield None
        for part in data.splitlines():
            if not 1<=len(part)<=_MAX_LINE:yield None;continue
            try:r=json.loads(part,object_pairs_hook=_unique)
            except (TypeError,ValueError,RecursionError,OverflowError):r=None
            yield r
        del data
def prepare(name,code):
    d=design()
    need(name in ('a','b')and code==digest(Path(__file__).resolve()),'code or tag')
    start,end=d['blocks'][0 if name=='a'else 1]
    need(datetime.now(timezone.utc).timestamp()>=end+30,'block open')
    p=HOME/('block-'+name+'.json')
    need(p==p.resolve()and not p.exists(),'closed result')
    report=dict(study=LOCK,code=code,name=name,**evaluate(source(),start,end))
    payload=json.dumps(report,sort_keys=True,allow_nan=False,indent=2).encode()
    with p.open('xb')as out:out.write(payload)
    print(digest(p))
    print(report['stats']['whole'])
    print(report['issues'])
if __name__=='__main__':prepare(*sys.argv[1:])
