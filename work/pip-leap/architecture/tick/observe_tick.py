"""Single finite observation study. Two anonymous endpoints and one local public price source."""
from collections import Counter,defaultdict
from datetime import datetime,timezone
from pathlib import Path
from decimal import Decimal
from hashlib import sha256
import ctypes,gzip,httpx,io,json,math,os,re,sys,time
DIR=Path(__file__).resolve().parent
CODE=DIR.parents[2]/'pip-marks'
RUNTIME=DIR.parents[3]/'outputs/crypto_consensus/runtime/mainnet'
sys.path.insert(0,str(CODE))
sys.path.insert(0,str(DIR.parent/'comparison'))
import sample as local
from data import spot_public as spot,spot_teams as teams
from agents import spot_panel as panel
ROOT=DIR/'capture'
def utc(y,m,d,h,i,s):return int(datetime(y,m,d,h,i,s,tzinfo=timezone.utc).timestamp())
START=utc(2026,12,26,22,24,35)
WARM=utc(2026,12,26,22,2,10)
STOP=utc(2026,12,27,10,23,10)
N=36
FREQ=1200
SFILE=DIR/'capture-lock.json'
FORMAT='public-v1'
J=local.dump
def digest(b):return sha256(b).hexdigest()
def stamp(t):return datetime.fromtimestamp(t,timezone.utc).isoformat(timespec='seconds')
def check(v,msg='invalid'):
    if not v:raise ValueError(msg)
def grid():
    jobs=[(t,'local',i)for i,t in enumerate(range(WARM,STOP+1,60))]
    jobs.extend((START+i*FREQ,'tick',i)for i in range(N))
    jobs.extend((START+i*FREQ-120,'info',i//3)for i in range(0,N,3))
    return sorted(jobs)
def paths():
    return {p.name:p for p in (DIR/'observe_tick.py',DIR/'test_collect.py',DIR/'Method.md',
            DIR.parent/'comparison/sample.py',CODE/'data/spot_public.py',CODE/'data/spot_teams.py',CODE/'agents/spot_panel.py',CODE/'core/spot_research.py')}
def hashes():return {k:digest(v.read_bytes())for k,v in paths().items()}
def record(p,b):
    check(p.resolve()==p and not p.is_symlink())
    with p.open('xb')as f:f.write(b)
def freeze():
    check(not SFILE.exists()and time.time()<WARM-40)
    record(SFILE,J(dict(format=FORMAT,files=hashes(),slots=N,start=START,frozen=time.time())))
    print('capture lock',digest(SFILE.read_bytes()))
def seal():
    check(SFILE.resolve()==SFILE)
    data=SFILE.read_bytes();q=local.uns(data)
    check(q['frozen']<WARM-40 and q['slots']==N and q['format']==FORMAT and q['start']==START and q['files']==hashes(),'lock changed')
    return digest(data)
def name(k,i):
    check(k in ('local','tick','info')and type(i)is int and 0<=i<=999)
    return ROOT/f'{k}-{i:03d}.json.gz'
def encode(x):
    b=io.BytesIO()
    with gzip.GzipFile(filename='',fileobj=b,mode='wb',mtime=0,compresslevel=4)as z:z.write(J(x))
    return b.getvalue()
def expand(path):
    check(path.resolve()==path and path.stat().st_size<7000000)
    with gzip.open(path,'rb')as z:
        b=z.read(12*1024**2)
        check(not z.read(1))
    return local.uns(b)

def live_ok(now):
    """Health only, no authorizations, wallet, RPC or account lookups."""
    try:
        if RUNTIME.resolve()!=RUNTIME or (RUNTIME/'STOP').exists()or not (RUNTIME/'DISARM').is_file():return False
        p=RUNTIME/'status.json'
        if p.resolve()!=p or not 0<p.stat().st_size<12*1024**2:return False
        u=local.uns(p.read_bytes());w=u['portfolio']
        return (u['mode']=='live'and u['paper']is False and u['fault_streak']==0 and
            0<=now-u['at']<105 and len(u['workers'])==12 and
            all(w[k]is False for k in ['authorized','connected','pending','armed'])and w['positions']==[]and
            all(r['approved']is False and r['entered']is False for r in u['scans']))
    except (KeyError,ValueError,OSError,TypeError,OverflowError,RecursionError):return False
def local_rows(a):
    rows=[]
    for team in a['teams']:
        if team['faults'] or team['tracking']:continue
        for r in team['rows']:
            k=r['team'];s=r['symbol'];t=r['at']
            check(k==team['key']and k in local.TEAMS and teams.team_for(r['base'])==k)
            check(s==r['base']+r['quote']and r['quote']in ('USDT','USDC')and type(s)is str and s.isalnum()and len(s)<=36)
            check(all(local.number(r[d])and r[d]>0 for d in ['price','bid','ask','at']))
            check(r['bid']<r['ask'] and 0<=a['as_of']-t<=120)
            rows.append([s,k,t,r['price'],r['bid'],r['ask']])
    check(rows and len({r[0] for r in rows})==len(rows))
    return dict(at=a['as_of'],cycle=a['cycle'],faults=a['faults'],rows=sorted(rows))
FIELDS='symbol lastPrice openPrice highPrice lowPrice bidPrice askPrice bidQty askQty priceChange priceChangePercent weightedAvgPrice quoteVolume volume lastQty count closeTime'.split()
def literal(x):
    if type(x)in (str,int,bool)or x is None:return x
    if isinstance(x,Decimal)and x.is_finite()and abs(x.adjusted())<=44:return format(x,'f')
    return None
def tick_rows(data):
    check(type(data)is list and 0<len(data)<25000)
    rows=[]
    for d in data:
        if type(d)is not dict:continue
        k=d.get('symbol')
        if type(k)is str and k.endswith(('USDT','USDC'))and 4<len(k)<=36 and k.isalnum():
            rows.append({f:literal(d.get(f))for f in FIELDS})
    check(rows)
    return rows
def info_rows(data):
    markets=spot._markets(data)
    raw=data['symbols']
    counts=Counter(d.get('symbol')for d in raw if isinstance(d,dict)and type(d.get('symbol'))is str)
    out={}
    for d in raw:
        if type(d)is not dict:continue
        s=d.get('symbol')
        if type(s)is not str or s not in markets or counts[s]!=1:continue
        filters=d.get('filters')
        f=[q for q in filters if isinstance(q,dict)and q.get('filterType')=='PRICE_FILTER']if type(filters)is list else []
        out[s]=dict(market=list(markets[s]),grid={k:literal(f[0].get(k)) for k in ['tickSize','minPrice','maxPrice']}if len(f)==1 else None)
    check(out)
    return dict(rows=out,ambiguous=len(markets)-len(out))

def meta_for(i,lock):
    it=i//3
    p=name('info',it)
    if not p.exists():return False
    v=load_sample(START+it*3*FREQ-120,'info',it,lock)
    return v['status']=='ready' and 0<time.time()-v['received']<3600
def load_sample(t,k,i,lock):
    d=expand(name(k,i));check(d['t']==t and d['kind']==k and d['n']==i and d['lock']==lock,'receipt')
    if d['status']=='ready':
        check(t<=d['began']<=d['received']<=t+25)
        check(0<len(d['data']['rows'])<25000)
        if k!='local':check(t<=d['began']<=d['sent']<=t+12)
        if k=='local':check(0<=d['received']-d['data']['at']<=120)
    else:check('data'not in d)
    return d
def observe(t,k,i,lock,blocked):
    x=dict(t=t,kind=k,n=i,lock=lock,began=time.time())
    if x['began']>t+8:return x|dict(status='late')
    check(t<=x['began'])
    if blocked and k!='local':return x|dict(status='stopped')
    if not live_ok(time.time()):return x|dict(status='not_idle')
    if k=='tick'and not meta_for(i,lock):return x|dict(status='missing_metadata')
    try:
        a,b,packet=local.readlocal()
        if k=='local':
            data=local_rows(packet)
        else:
            if packet['faults']or not live_ok(time.time()):return x|dict(status='not_ready')
            # One attempt only. Record the intent before the anonymous read.
            if time.time()>t+11:return x|dict(status='delayed')
            check(lock==seal())
            intent=name(k,i).with_suffix('.attempt')
            if intent.exists():return x|dict(status='already_attempted')
            record(intent,J(dict(kind=k,i=i,t=t,lock=lock)))
            x['sent']=time.time()
            if x['sent']>t+12:return x|dict(status='delayed')
            if k=='info':
                d=spot._download(spot._INFO,spot._INFO_LIMIT,x['sent'])
                data=info_rows(d)
            else:
                d=spot._download(spot._TICKERS,spot._TICKER_LIMIT,x['sent'])
                data=dict(rows=tick_rows(d))
            b=time.time()
        if t<=x['began']<=b<=t+25:
            return x|dict(status='ready',received=b,data=data)
        return x|dict(status='out_of_window')
    except spot.PublicError as err:
        n=re.search(r'HTTP ([0-9]{3})',str(err))
        return x|dict(status='http_block',code=int(n[1])if n else None,retry_at=err.retry_at)
    except (KeyError,TypeError,ValueError,RuntimeError,OSError,ArithmeticError,httpx.HTTPError,httpx.StreamError)as err:
        return x|dict(status='unavailable',error=type(err).__name__)

def inventory(g,lock):
    counts=Counter()
    for t,k,i in g:
        p=name(k,i)
        if p.exists():
            v=load_sample(t,k,i,lock);counts[k,v['status']]+=1
        elif time.time()>t+25:counts[k,'missed']+=1
    return dict(counts)
def run():
    lock=seal()
    check(ROOT.resolve()==ROOT)
    ROOT.mkdir(exist_ok=True)
    print('study',stamp(time.time()),'through',stamp(STOP),lock)
    blocked=False
    for t,k,i in grid():
        p=name(k,i)
        if p.is_file():
            r=load_sample(t,k,i,lock)
        else:
            while time.time()<t:
                time.sleep(min(30,max(.02,t-time.time())))
            r=observe(t,k,i,lock,blocked)
            record(p,encode(r))
            check(load_sample(t,k,i,lock)==r)
        if r['status']in ('http_block','already_attempted'):blocked=True
        if k!='local':print(stamp(t),k,i,r['status'],len(r.get('data',{}).get('rows',[])),flush=True)
    print('done',inventory(grid(),lock))
def probe():
    print('watch only',live_ok(time.time()),'rounds',len(grid()),'local last',stamp(STOP))
    a,b,p=local.readlocal();summary=local_rows(p)
    print('local',len(summary['rows']),'faults',summary['faults'],'seconds',round(b-a,2))
    print('endpoints',spot._INFO,spot._TICKERS)
if __name__=='__main__':
    mode,=sys.argv[1:]
    if mode=='probe':probe()
    elif mode=='seal':freeze()
    elif mode=='status':print('checked',inventory(grid(),seal()))
    elif mode=='collect':run()
    else:raise ValueError('mode')
