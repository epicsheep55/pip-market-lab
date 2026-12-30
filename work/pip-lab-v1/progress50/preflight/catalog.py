"""Offline screening only. Compare full fixed decisions before assigning new pricing work."""
import csv,sys,re,json,io,hashlib
from pathlib import Path
from collections import Counter,defaultdict
from collections.abc import Mapping
from types import MappingProxyType
from dataclasses import dataclass
from datetime import datetime,timedelta,timezone
from itertools import combinations
if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)):
    raise RuntimeError("Requires Python 3.12 with -B -I -S and assertions enabled")
HERE=Path(__file__).resolve().parent
P=HERE.parent
PIN={
 "Accounts.csv": "3814b6fac5de9d28fcdeae803096a2b4c3493d486bf0cd7fc7a34af9d32bd15f",
 "Nominations.csv": "3fb75abb07f17a36e1e11271a20682714d2c054abcba83315323d19529cd5465",
 "evidence/round6/Dispatch.json": "e0fd5121fcf193a5f6e0c0bffe847259c46c5acc1c849065c61963725ef7b85a",
 "leaveout/Accounts.csv": "bccc1efb9753a48620314a62374c4fd73f106520317438732d2c4706abe9e2ca",
 "leaveout/Receipt.json": "b6c5d7dd72ed057a6ca3e0969885be7db2c065b8831b7b8d4d836db4af57b2aa",
 "preflight/Verified.json": "513153f500d53973a617d41c8560e2dff784fb615470891e5050bfdbc691953f",
 "preflight/compare_picks.py": "4fb700d16b2075e8f10c59c4d4282ba194b1bb2528529fef8df3e118bc35252d",
 "preflight/owners.py": "f76216b4ab93b33303bb7ed3b642b2a3721344c1f14ee548617ecab6da7b45be",
 "preflight/review.py": "643f3fac9483928ae68f22ff9b9939f684c92834228d12d1f7dd554eab6766c4",
 "support/Accounts.csv": "19c9461000d240cb938818e0c6d61c045d293b42809ae0f771a98b4b9149eabd",
 "support/Availability-choices.csv": "c203f6d01a71a680ffebd11452f669827948ea3b7f511cb202cc04b47134e360",
 "support/Availability-schedules.csv": "5b5af6c144e8a68547e8c467a3905572dbb27e34d9443aec42540ecb5ebf6787",
 "support/Choices.csv": "2bbc9608099430656d5bf3ea01899ed7f33a27c0678bce7e9e42f0d52b4a4200",
 "support/Earlier.csv": "1d497cfd201e83c4acdea9233f106a984717a86ff7e6e65e4026689610f33cae",
 "support/Limited-accounts.csv": "60344c71d4f4e71ba9be33f172e79a9f306b28656bbdf9033c5b864c7520c2fc",
 "transfer/Accounts.csv": "43f5fc581d870d7dcf612b11880f4a632931c9015affab4886cd8ce6d0a4f408",
 "transfer/Nominations.csv": "fba2bfc1b57aabf26a9a5bba1c31ea567ca9cae62e24988ce18866b8b22b68d4"
}
def digest(b):
    return hashlib.sha256(b).hexdigest()
def source(name):
    f=P/name
    assert f.is_file() and f==f.resolve() and f.is_relative_to(P)
    data=f.read_bytes()
    assert digest(data)==PIN[name],name
    return data
for _n in PIN:
    if _n.endswith('.py'):source(_n)
sys.path.insert(0,str(HERE))
import review
def clock(start,total):
    a=datetime.fromisoformat(start).replace(tzinfo=timezone.utc)
    return tuple((a+timedelta(hours=6*i)).strftime('%Y-%m-%dT%H:%MZ')for i in range(total))
TIMES={'early':clock('2024-07-08',1528),'later':clock('2025-08-01',2056)}
ASSETS=review.choices.NAMES-{''}
SCOPES={'all','blocked/tao_zec'}|{prefix+'/'+s.lower() for prefix in ('without','blocked')for s in ASSETS}
FEES={0,200,310,3100}
WEEK='robustness/omit_jump'
FLAG='robustness/peer_drop'
def validate(scope,fee):
    assert type(fee)is int and fee in FEES and scope in SCOPES
def rows(name):
    return csv.DictReader(io.StringIO(source(name).decode('ascii')),strict=True)
@dataclass(frozen=True,slots=True)
class FixedBatch(Mapping):
    period:str
    schedules:Mapping
    def __post_init__(self):
        assert self.period in TIMES
        object.__setattr__(self,'schedules',MappingProxyType(dict(self.schedules)))
    def __getitem__(self,k):return self.schedules[k]
    def __iter__(self):return iter(self.schedules)
    def __len__(self):return len(self.schedules)
def read_batch(blob,period,prior=()):
    dates=TIMES[period]
    assert isinstance(blob,bytes) and len(blob)<=32_000_000
    it=csv.reader(io.StringIO(blob.decode('ascii')),strict=True)
    assert next(it,None)==['rule','decision_utc','symbol']
    names={}
    for row in it:
        assert len(row)==3
        k,t,s=row
        assert re.fullmatch('[a-z][a-z0-9_]{0,47}(/[a-z][a-z0-9_]{0,47})?',k) and k not in prior
        series=names.setdefault(k,[])
        assert len(names)<=128 and len(series)<len(dates)
        assert dates[len(series)]==t and s in review.choices.NAMES
        series.append(s)
    assert names and all(len(series)==len(dates) for series in names.values())
    return FixedBatch(period,{k:frozenset((i,s)for i,s in enumerate(seq) if s)for k,seq in names.items()})
def signature(picks,period):
    full=['']*len(TIMES[period])
    for i,s in picks:
        assert type(i)is int and 0<=i<len(full) and s in ASSETS and not full[i]
        full[i]=s
    return digest(','.join(full).encode('ascii'))
def blocked(name):return 'blocked/'+name.replace('+','_').lower()
def excluded(name,rule):return 'without/'+name.lower()+'/'+rule
def build(period):
    dates=TIMES[period]
    picks=dict(read_batch(source('Nominations.csv'if period=='later'else 'support/Earlier.csv'),period))
    stack=defaultdict(list)
    def add(k,t,s):
        line=stack[k]
        assert len(line)<len(dates) and dates[len(line)]==t and s in review.choices.NAMES
        line.append(s)
    if period=='early':
        for row in rows('transfer/Nominations.csv'):
            if row['period']==period:add(row['rule'],row['decision_utc'],row['symbol'])
    for row in rows('support/Choices.csv'):
        if row['period']!=period:continue
        for k in ('weekly','confirmed','plurality'):
            add(k,row['decision_utc'],row[k])
    for row in rows('support/Availability-choices.csv'):
        if row['period']==period:add(blocked(row['omitted']),row['decision_utc'],row['symbol'])
    for key,seq in stack.items():
        name=WEEK if key=='weekly'else key
        assert len(seq)==len(dates)
        a=frozenset((i,s)for i,s in enumerate(seq) if s)
        assert a and picks.setdefault(name,a)==a
    source_map={k:dict(scope=k if k.startswith('blocked/')else 'all',fingerprint=signature(v,period),fees={})
                for k,v in picks.items()}
    for r in rows('support/Availability-schedules.csv'):
        if r['period']==period:
            k='plurality' if r['omitted']=='full'else blocked(r['omitted'])
            assert source_map[k]['fingerprint']==r['sha256'] and int(r['nominations'])==len(picks[k])
    original='early'if period=='early'else 'full'
    offsets=json.loads(source('leaveout/Receipt.json'))
    for key,h in offsets['assignments'].items():
        p,coin,rule=key.split('|')
        if p!=original:continue
        k=excluded(coin,rule)
        assert k not in source_map and re.fullmatch('[a-f0-9]{64}',h)
        source_map[k]=dict(scope='without/'+coin.lower(),fingerprint=h,fees={})
    def record(name,row,path):
        fee=int(row['micro'])
        item=source_map[name]
        validate(item['scope'],fee)
        assert fee not in item['fees'] and row['missing']==row['unresolved']=='0'
        item['fees'][fee]=path
    first='transfer/Accounts.csv'if period=='early'else 'Accounts.csv'
    for row in rows(first):
        if (row.get('period')=='early'if period=='early'else row.get('span')=='all'):
            record(row['rule'],row,first)
    for row in rows('support/Accounts.csv'):
        if row['period']==period and row['strategy']!='weekly':record(row['strategy'],row,'support/Accounts.csv')
    for row in rows('support/Limited-accounts.csv'):
        if row['period']==period:record(blocked(row['omitted']),row,'support/Limited-accounts.csv')
    for row in rows('leaveout/Accounts.csv'):
        if row['period']==original:record(excluded(row['omitted'],row['rule']),row,'leaveout/Accounts.csv')
    assert len(picks)==(21 if period=='early'else 35)
    assert len(source_map)==len(picks)+21
    assert sum(len(v['fees']) for v in source_map.values())==(78 if period=='early'else 166)
    for k,v in source_map.items():
        expect=({0,200}if v['scope']!='all'else set()if period=='early' and k.startswith('ideas/')else FEES)
        assert set(v['fees'])==expect
    return dict(period=period,picks=picks,registry=source_map)
def analyse(db,batch,scope,fee):
    """Never grant use of a strategy. Reuse is conditional on the frozen execution assumptions."""
    validate(scope,fee)
    period,known,registry=db['period'],db['picks'],db['registry']
    assert isinstance(batch,FixedBatch) and batch.period==period
    assert 0<len(batch)<=128 and not (batch.keys() & registry.keys())
    unavailable=set()if scope=='all'else set(scope.split('/')[1].upper().split('_'))
    signatures={}
    for k,v in batch.items():
        assert isinstance(v,frozenset)
        signatures[k]=signature(v,period)
        assert not any(s in unavailable for i,s in v)
    checks=review.pairs(batch,known)
    keepers={}
    report={}
    for k,result in checks.items():
        h=signatures[k]
        exact=sorted(n for n,r in registry.items() if r['fingerprint']==h)
        same=[n for n in exact if registry[n]['scope']==scope]
        scored=[n for n in same if fee in registry[n]['fees']]
        keeper=keepers.get(h)
        if not batch[k]:action='hold empty proposal'
        elif FLAG in exact:action='preserve prior rounding warning and withhold'
        elif keeper:action='review once under '+keeper+' and follow its decision'
        elif scored:action='compare frozen terms before reusing the recorded result'
        elif same:action='reuse scheduled picks only, no account found at this charge'
        elif exact:action='different market constraints, compare assumptions separately'
        elif result['related']:action='one reviewer for the differences'
        else:action='check the idea and trading assumptions'
        keepers.setdefault(h,k)
        report[k]=dict(action=action,keeper=keeper,exact=exact,matching_scope=same,recorded=scored,
                   references=[registry[n]['fees'][fee] for n in scored],related=result['related'],
                   picks=len(batch[k]),fingerprint=h)
    return report
def combine(db,blobs):
    proposed={}
    for body in blobs:
        incoming=read_batch(body,db['period'],set(db['registry'])|set(proposed))
        assert len(incoming)+len(proposed)<=128
        proposed.update(incoming)
    assert proposed
    return FixedBatch(db['period'],proposed)
def candidate(filename):
    assert re.fullmatch('[a-zA-Z0-9_-]+[.]csv',filename)
    f=HERE/filename
    assert f==f.resolve() and f.is_file() and f.stat().st_size<=32_000_000
    return f.read_bytes()
def audit():
    review.verify()
    out={}
    for period in TIMES:
        db=build(period)
        reg=db['registry']
        overlap=[]
        for u,v in combinations(sorted(db['picks']),2):
            x,y=db['picks'][u],db['picks'][v]
            if 20*len(x&y)>=19*len(x|y):
                overlap.append([u,v,len(x&y),len(x|y)])
        n=len(reg)
        digest_groups=Counter(x['fingerprint'] for x in reg.values())
        out[period]=dict(schedules=n,unique=len(digest_groups),complete=len(db['picks']),
                  exact_only=n-len(db['picks']),pairs=len(db['picks'])*(len(db['picks'])-1)//2,
                  near=overlap,accounts=sum(len(v['fees'])for v in reg.values()),unscored=sum(not v['fees']for v in reg.values()))
    return out
if __name__=='__main__':
    if sys.argv[1:]==['verify']:
        print(json.dumps(audit(),indent=2))
    elif len(sys.argv)>=6 and sys.argv[1]=='check':
        _,period,scope,f,*files=sys.argv[1:]
        assert f in {'0','200','310','3100'} and len(files)<=128
        validate(scope,int(f))
        review.verify()
        db=build(period)
        proposals=combine(db,(candidate(name)for name in files))
        print(json.dumps(dict(period=period,scope=scope,extra_millionths=int(f),
                    checks=analyse(db,proposals,scope,int(f))),indent=2))
    else:
        raise SystemExit('verify or check PERIOD SCOPE FEE FILE.csv [NEXT.csv ...]')
