"""Offline diagnostic on a fixed, earlier archive. No requests, keys or wallet state."""
import hashlib,json,sys,math,itertools
from datetime import datetime,timezone
from collections import Counter,defaultdict
from statistics import median
from dataclasses import dataclass
from pathlib import Path
from solders.pubkey import Pubkey
HERE=Path(__file__).resolve().parent
WORK=HERE.parents[2]
STAGE=WORK/'pip-marks'
SOURCE=WORK/'pip-next-lab/frozen.jsonl'
DIGEST='679af4e3cacf0a2146c1610c3cbd417b9d0358dc92998fbe4406f9e6d870b2b5'
DESIGN='46f7ce0279061b2b444c610649870a2e2c65cdfcf632f17f6c3bae0258203394'
sys.path.insert(0,str(STAGE))
from agents.strength import REQUIRED,MARKET,ORIGINAL,qualified
from core.models import AGENTS,VETOES
from core.voting_engine import tally
from live.tokens import USDC,WSOL,TOKEN_PROGRAM,TOKEN_2022
def check(b,why='record mismatch'):
    if not b:raise ValueError(why)
def digest(p):
    check(p.resolve()==p)
    with p.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def valid(x):
    try:return isinstance(x,str) and len(x)<=44 and x!='1'*32 and str(Pubkey.from_string(x))==x
    except ValueError:return False
def iso(x):return datetime.fromtimestamp(x,timezone.utc).isoformat()
def code(k):return hashlib.sha256(json.dumps(k,separators=(',',':')).encode()).hexdigest()
def encode(q):return (json.dumps(q,allow_nan=False,sort_keys=True,separators=(',',':'))+'\n').encode()
@dataclass(frozen=True,slots=True)
class Observation:
    when:float
    cycle:int
    identity:tuple
    yes:int
    no:frozenset
    veto:frozenset
    approved:bool
    entered:bool
    name:str
def convert(v):
    check(type(v['cycle'])is int and v['cycle']>0)
    check(type(v['at'])in (float,int)and math.isfinite(v['at'])and 0<v['at']<1798304262.5880082)
    check(type(v['approved'])is bool and type(v['entered'])is bool)
    check(v['source']==v['mode']=='live')
    if v['reference_only']is True:
        check(v['roster']==ORIGINAL and not v['entered'] and not v['approved']);return None
    check(v['reference_only']is False and v['roster']==MARKET)
    check(v['event']==('approval'if v['approved']else 'skip')and not v['entered'])
    e=v['evidence']
    check(v['mint']==e['mint']and v['symbol']==e['symbol'] and e['source']=='live')
    check(e['dex_id']in ('raydium','pumpswap') and e['quote_mint']in (USDC,WSOL)and e['token_program']in(TOKEN_PROGRAM,TOKEN_2022))
    check(all(map(valid,[v['mint'],e['pair']]))and len({e['mint'],e['pair'],e['quote_mint']})==3)
    key=e['mint'],e['pair'],e['dex_id'],e['quote_mint'],e['token_program']
    d=tally(v['votes'],tuple(v['faults']))
    check(len(v['votes'])==12 and d.faults==() and d.yes==v['yes']and type(v['yes'])is int)
    no=frozenset(z['agent']for z in v['votes']if z['vote']=='NO')
    check(frozenset(v['vetoes'])==frozenset(d.vetoes)==no&VETOES and len(d.vetoes)==len(v['vetoes']))
    check(qualified(d)==(not no&REQUIRED and len(no)<=2))
    check(not v['approved']or qualified(d))
    short=v['symbol']if v['symbol']in {'BIRB','TAPP','Freenet','SOLC','JOB'} else 'Other'
    return Observation(v['at'],v['cycle'],key,v['yes'],no,frozenset(d.vetoes),v['approved'],v['entered'],short)
def rows():
    check(digest(SOURCE)==DIGEST and digest(HERE/'Method.md')==DESIGN,'revision')
    records=[];out=0
    with SOURCE.open(encoding='utf8')as stream:
        for line in stream:
            v=convert(json.loads(line))
            if v is None:out+=1
            else:records.append(v)
    check(out==383 and len(records)==4604,'record count')
    check(len({(r.identity[0],r.cycle)for r in records})==len(records))
    check(all(a.when<=b.when and a.cycle<=b.cycle for a,b in itertools.pairwise(records)))
    return records
def opportunity(items,cut=10,fields=5):
    check(cut in (2,10)and fields in (4,5))
    stats=Counter();past={};last=None;selected=[];by=Counter();cohorts=defaultdict(Counter)
    for i,sequence in itertools.groupby(items,key=lambda a:a.cycle):
        batch=list(sequence)
        check(1<=len(batch)<=3 and (not last or last<i))
        if last is None or i!=last+1 or len(batch)<3:
            past.clear();stats['starts_or_resets']+=1
        options=[];added=[]
        for j,obs in enumerate(batch):
            keys=obs.identity[:fields]
            if obs.identity[2]!='raydium':continue
            old=past.get(keys[0]);added.append(keys)
            if old is None or old[1]!=keys:continue
            gap=i-old[0]
            if 1<=gap<cut:options.append((old[0],j))
        if options:
            stats['repeat_rows']+=len(options)
            stats['one_per_batch']+=1
            _,pos=max(options)
            chosen=batch[pos]
            check(not chosen.approved and 'MIGRATION'in chosen.no)
            date=iso(chosen.when)[:13]
            cohorts[date]['ceiling']+=1
            selected.append([i,pos,code(chosen.identity)])
            by[chosen.identity]+=1
        if len(batch)==3:
            for obs in batch:
                k=obs.identity[:fields]
                past[k[0]]=i,k
            stats['full_batches']+=1
        else:stats['partial_batches']+=1
        last=i
    check(stats['one_per_batch']==len(selected))
    return dict(**stats,unique=len(by),by_hour={k:v['ceiling']for k,v in cohorts.items()},
                picked=selected)
def summary(records):
    scores=Counter(x.yes for x in records)
    risk=sum(bool(x.veto)for x in records)
    ray=[x for x in records if x.identity[2]=='raydium'];birb=[x for x in records if x.name=='BIRB']
    keys={x.identity for x in birb}
    check(len(keys)==1 and all(x.identity[2]=='raydium'for x in birb))
    check(all((x.identity in keys)==(x.name=='BIRB') for x in records))
    check(all('MIGRATION'in x.no and x.veto==VETOES for x in ray))
    options={f'cut{cut}_{fields}':opportunity(records,cut,fields)for fields in (4,5)for cut in (2,10)}
    high=[x for x in records if x.yes>=10]
    gaps=[b.cycle-a.cycle for a,b in itertools.pairwise(birb)]
    perhour=defaultdict(Counter)
    for o in records:
        h=iso(o.when)[:13]
        perhour[h]['all']+=1
        if o.identity[2]=='raydium':perhour[h]['outside']+=1
        if o.identity in keys:perhour[h]['repeat_example']+=1
    groups=[]
    for title,pop in [('All',records),('Raydium',ray),('BIRB',birb)]:
        groups.append(dict(label=title,rows=len(pop),best=max(x.yes for x in pop),
            markets=len({x.identity for x in pop}),votes=sum(x.yes>=10 for x in pop),
            cleared=sum(not x.veto for x in pop),blocked_by_both=sum(x.veto==VETOES for x in pop),
            preconditions=sum(not x.no&REQUIRED for x in pop),approvals=sum(x.approved for x in pop),entry_flags=sum(x.entered for x in pop)))
    return dict(start=iso(records[0].when),end=iso(records[-1].when),reviews=len(records),
        excluded=383,by_hour=perhour,points=groups,
        high=[dict(when=iso(x.when),tick=x.cycle,label=x.name,yes=x.yes,clear=not x.veto,
        required=sorted(x.no&REQUIRED),approved=x.approved)for x in high],
        yes=dict(scores),veto=risk,mandatory=sorted(REQUIRED),
        min_consecutive=sum(g==1 for g in gaps),example_hash=code(next(iter(keys))),
        median_interval=median(b.when-a.when for a,b in itertools.pairwise(birb)),
        options=options,source=DIGEST,method=DESIGN)
def save(d):
    p=HERE/'slots.json';check(p.resolve()==p);raw=encode(d)
    if p.exists():check(p.read_bytes()==raw)
    else:
        with p.open('xb')as f:f.write(raw)
    print(digest(p))
if __name__=='__main__':
    d=summary(rows())
    print(d['points'])
    print(d['veto'],d['min_consecutive'],d['median_interval'])
    print([(k,v['repeat_rows'],v['one_per_batch'],v['unique'])for k,v in d['options'].items()])
    if sys.argv[1:]==['save']:save(d)
