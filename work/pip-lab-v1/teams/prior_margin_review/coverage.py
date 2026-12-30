"""PIP-133 independent eligibility audit. No market files or strategy imports."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
ROOT = LAB / 'run01'
PLAN = 'ce786e2f0505741e62d7211623d17e0f9896af580df3ccfe157f6fb8698faf89'
RECEIPT = 'd5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e'
RULES = 'a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0'
PHASES = ('explore','validation','later')
DATES = {'majors':('2024-08','2025-08','2026-02','2026-08'),
         'solana':('2025-01','2025-12','2026-06','2026-12')}
GROUPS = {'majors':{'BNBUSDT','BTCUSDT','ETHUSDT','SOLUSDT','TAOUSDT','XRPUSDT','ZECUSDT'},
          'solana':{'BONKUSDC','JUPUSDC','ORCAUSDC','PYTHUSDC','RAYUSDC','SOLUSDC','WIFUSDC'}}
HOURS = (24,12,24,12,48,12,24,24,12,96,24,24)
REASONS = ('admit','unknown','insufficient','margin')
BALANCE = 8_000_000


def require(condition,message):
    if not condition:
        raise ValueError(message)


def environment():
    require(sys.version_info[:2] == (3,12) and sys.flags.no_site and sys.flags.isolated
            and sys.dont_write_bytecode and __debug__, 'use Python 3.12 -B -I -S')


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def emit(name,data):
    path = HERE / name
    blob = (json.dumps(data,indent=2,sort_keys=True)+'\n').encode('ascii')
    if not path.exists():
        with path.open('xb') as file:
            file.write(blob)
    require(path.read_bytes()==blob, 'output changed '+name)
    return digest(path)


def unique(pairs):
    obj = dict(pairs)
    require(len(pairs)==len(obj),'duplicate field')
    return obj


def read(file,expected):
    raw = file.read_bytes()
    require(sha256(raw).hexdigest()==expected, 'changed input '+file.name)
    return json.loads(raw,object_pairs_hook=unique)


def load():
    require(digest(LAB/'prior_margin'/'Plan.md')==PLAN,'changed plan')
    receipt=read(ROOT/'receipt.json',RECEIPT)
    require(receipt['plan']==RULES and len(receipt['records'])==12, 'input roster')
    result={}
    for item in receipt['records']:
        number=item['worker']
        report=read(ROOT/f'arm-{number:02d}.json',item['sha'])
        require(report['arm']==number and 1<=number<=12 and report['plan']==RULES,'arm identity')
        require(set(report['books'])==set(DATES),'basket identities')
        for basket,book in report['books'].items():
            require(book['id']==number and book['duration']==HOURS[number-1],'holding horizon')
            for row in book['outcomes']:
                require(row['id']==number and row['group']==basket,'wrong key')
                phase,cost=row['phase'],row['scenario']
                key=(basket,number,phase,cost)
                require(key not in result and cost in ('standard','stress','lower'),'duplicate account')
                index=PHASES.index(phase)
                require((row['start'],row['end'])==DATES[basket][index:index+2],'window boundaries')
                result[key]=row
    require(len(result)==216,'original roster incomplete')
    return result


def unix(month):
    return int(datetime.strptime(month,'%Y-%m').replace(tzinfo=timezone.utc).timestamp())


def valid_start(d,coin,buy,size,first,last,basket,hours,previous):
    require(all(type(n) is int for n in (d,buy,size)) and coin in GROUPS[basket], 'ticket fields')
    require(first<=d and d%21600==0 and previous<d and buy==d+3600 and
            buy+3600*hours<last and 420000<=size<=620000 and size%10000==0,'ticket timing')


def events(row):
    """A single lot occupies the book. Emit its decision before exposing its result."""
    first,last=unix(row['start']),unix(row['end'])
    hours=HOURS[row['id']-1]
    basket=row['group']
    previous=first-1
    for i,t in enumerate(row['trades']):
        d,coin,buy,size=t[0],t[1],t[2],t[5]
        valid_start(d,coin,buy,size,first,last,basket,hours,previous)
        yield d,'decide',(coin,size),i
        end,why,pnl=t[3],t[4],t[7]
        require(type(end) is int and end%3600==0 and type(pnl) is int and
                ((why=='time' and end==buy+3600*hours) or
                 (why=='stop' and buy<=end<buy+3600*hours)),'sale timing')
        yield end,'close',(coin,size),pnl
        previous=end
    gap=row['unresolved']
    if gap is not None:
        coin,size=gap['asset'],gap['size']
        valid_start(gap['decision'],coin,gap['entry'],size,first,last,basket,hours,previous)
        yield gap['decision'],'decide',(coin,size),len(row['trades'])
        missing=gap['unknown']
        require(type(missing) is int and missing%3600==0 and
                gap['entry']<=missing<=gap['entry']+hours*3600,'missing exit time')
        yield missing,'unknown',(coin,size),None


class Memory:
    def __init__(self):
        self.results=defaultdict(list)
        self.gaps=set()
        self.last=-1

    def decide(self,t,key):
        require(self.last<t,'same-hour or future outcome')
        if key in self.gaps:
            return 'unknown'
        items=self.results[key]
        if len(items)<2:
            return 'insufficient'
        return 'admit' if sum(items)>max(0,max(items)) else 'margin'

    def observe(self,t,key,net):
        require(self.last<t,'out-of-order history')
        self.last=t
        if net is None:
            self.gaps.add(key)
        else:
            self.results[key].append(net)


def coverage(data):
    masks={}
    paths={}
    for basket in DATES:
        for rule in range(1,13):
            memory=Memory()
            for phase in PHASES:
                row=data[basket,rule,phase,'standard']
                decisions=[]
                for t,action,key,value in events(row):
                    if action=='decide':
                        require(value==len(decisions),'original decision index')
                        decisions.append(memory.decide(t,key))
                    else:
                        memory.observe(t,key,value)
                if phase=='explore':
                    continue
                gap=row['unresolved'] is not None
                last=decisions.pop() if gap else None
                counts=Counter(decisions)
                original=len(decisions)
                kept=counts['admit']
                require(original==row['n']==sum(counts[r] for r in REASONS),'coverage conservation')
                label=f'{basket}/{rule:02d}/{phase}'
                masks[label]=decisions
                paths[label]=dict(original_sales=original,retained=kept,skipped=original-kept,
                    insufficient=counts['insufficient'],unknown=counts['unknown'],margin=counts['margin'],
                    unresolved=gap,unresolved_decision=last,
                    kept_and_skipped=0<kept<original, original_100=original>=100,retained_100=kept>=100)
    counts={}
    for phase in PHASES[1:]:
        rows=[v for k,v in paths.items() if k.endswith('/'+phase)]
        known=[r for r in rows if not r['unresolved']]
        counts[phase]=dict(paths=len(rows),completed=len(known),unknown_paths=len(rows)-len(known),
            original_100_completed=sum(r['original_100'] for r in known),
            retained_100_completed=sum(r['retained_100'] for r in known),
            mixed_completed=sum(r['kept_and_skipped'] for r in known),
            idle_completed=sum(r['retained']==0 for r in known),
            all_released_sales_including_prefixes={field:sum(r[field] for r in rows)
                for field in ('original_sales','retained','insufficient','unknown','margin')})
    return dict(plan=PLAN,input_receipt=RECEIPT,method=digest(Path(__file__)),summary=counts,paths=paths),masks


if __name__=='__main__':
    environment()
    report,masks=coverage(load())
    print(emit('Coverage.json',report))
    print(emit('Decisions.json',masks))
    print(json.dumps(report['summary']))
