"""PIP-214 immutable source list, assertions and report serialization. No live data access."""
from pathlib import Path
import csv,hashlib,io,json,sys,datetime as dt
from decimal import Decimal as N,getcontext,ROUND_FLOOR,ROUND_CEILING
from collections import defaultdict,Counter
from itertools import product
getcontext().prec=76
HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
TEAMS=HERE.parents[1]
SYMS='BNB BTC ETH SOL TAO XRP ZEC'.split()
SRC={
    'income_retest/ledger':'AccountsUSD AdmissionUSD ConcentrationUSD MonthlyUSD OmissionsUSD PassiveUSD RiskUSD SalesUSD',
    'quantity_hold':'Accounts Monthly Sales Checkpoints Transfers Reviews',
    'income_bound':'Summary Months Decisions',
    'net_hold':'Accounts Sales Monthly',
    'moving_size':'AccountsUSD Sales MonthlyUSD'
}
inputs=[TEAMS/g/(s+'.csv') for g,names in SRC.items() for s in names.split()]
inputs += [LAB/'venue_public'/(s+'.csv') for s in SYMS]
inputs += [TEAMS/'spot_fit_213/kucoin_rules.json',LAB/'venue_public/Manifest.json']
inputs += [TEAMS/'quantity_hold/Accounts.json',TEAMS/'net_hold/Exclusions.json']
inputs += [HERE/s for s in ('Scope.md','ReaderChanges.json','proof.py','book.py','earlier.py','run.py')]
indicators=Counter()
def must(v,*msg):
    if not v:raise ValueError(msg)
def raw(f):
    must(f.resolve()==f and f.is_relative_to(LAB) and f.is_file(),'file',f.name)
    return f.read_bytes()
def sha(b):return hashlib.sha256(b).hexdigest()
def identity():return {f.relative_to(LAB).as_posix():sha(raw(f))for f in inputs}
def encode(obj):
    return (json.dumps(obj,sort_keys=True,ensure_ascii=True,separators=(',',':'),allow_nan=False,
                       default=lambda v:format(v,'f') if isinstance(v,N) else None)+'\n').encode('ascii')
def save(name,d):
    p=HERE/name
    must(p.parent==HERE,'destination')
    b=encode(d)
    if not p.exists():
        with p.open('xb')as h:h.write(b)
    must(raw(p)==b,'changed',name)
    print(name,sha(b))
def pin(name):
    o=identity()
    must(o['venue_public/Manifest.json']=='da449729bfeef5bb1034803abc99d4a430e14d4cd274070e8d202f8c4d60879e','manifest')
    for sym,h in json.loads(raw(LAB/'venue_public/Manifest.json'))['files'].items():
        must(o['venue_public/'+sym]==h,'source file',sym)
    save(name,{'inputs':o})
def read(path):
    f=TEAMS/(path+'.csv')
    must(f in inputs,'unbound',path)
    rows=csv.DictReader(io.StringIO(raw(f).decode('ascii')))
    header=rows.fieldnames
    must(len(set(header))==len(header),path)
    result=list(rows)
    must(all(None not in r and None not in r.values()for r in result),'short row',path)
    return result
def by(rows,key):
    out=defaultdict(list)
    for r in rows:out[r[key]].append(r)
    return dict(out)
def unique(rows,*keys):
    out={tuple(r[k] for k in keys):r for r in rows}
    must(len(out)==len(rows),'not unique',keys)
    return out
def check(what,row,expect,tag='',eps=N('1e-28')):
    for k,v in expect.items():
        obs=row[k]
        if type(v) in (int,N):
            must(obs not in (None,''),'unexpected blank',what,k,tag)
            same=abs(N(obs)-v)<=eps
        else:same=str(obs)==('' if v is None else str(v))
        must(same,what,tag,k,v,obs)
        indicators[what]+=1
def total(rows,k):return sum((N(r[k])for r in rows),N(0))
def cents(x):return (N(x)*100).to_integral_value(rounding=ROUND_FLOOR)/100
def stamp(t):return dt.datetime.fromtimestamp(t,dt.timezone.utc).strftime('%Y-%m-%dT%HZ')
def epoch(s):return int(dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp())
def require_env():
    must(__debug__ and sys.version_info[:2]==(3,12) and sys.flags.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site)
if __name__=='__main__':
    require_env()
    pin('Frozen.json')
