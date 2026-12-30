"""Fixed public index comparisons. Separate from runtime and account data."""
from pathlib import Path
import hashlib,sys,json,os,math,time,re
from collections import Counter
from solders.pubkey import Pubkey
import httpx
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]/'pip-marks'
OUT=HERE/'sources'
L=HERE.parents[3]/'outputs/crypto_consensus/runtime/mainnet'
CG='https://tokens.coingecko.com/solana/all.json'
IDS='https://api.coingecko.com/api/v3/coins/list?include_platform=true&status=active'
JUP='https://api.jup.ag/tokens/v2/search'
RPC='https://api.mainnet-beta.solana.com'
RC='https://api.rugcheck.xyz/v1/tokens/'
U='EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v'
W='So11111111111111111111111111111111111111112'
COINS={
 'ORCA':('orca','Orca'),
 'RENDER':('render-token','Render'),
 'HNT':('helium','Helium'),
 'JTO':('jito-governance-token','Jito'),
 'KMNO':('kamino','Kamino Finance'),
 'DRIFT':('drift-protocol','Drift Protocol'),
 'IO':('io','io.net'),
 'MOBILE':('helium-mobile','Helium Mobile')}
def need(ok,why='invalid'):
    if not ok:raise ValueError(why)
def addr(s):
    try:return type(s)is str and 32<=len(s)<=44 and str(Pubkey.from_string(s))==s and s!='1'*32
    except (ValueError,TypeError,OverflowError,UnicodeError):return False
def uint(x,maxval):return type(x)is int and 0<=x<=maxval
def text(x):return x if type(x)is str and x.isascii()and len(x)<=120 else''
def name(x):return re.sub('[^a-z0-9]+','',text(x).lower())
def sha(b):return hashlib.sha256(b).hexdigest()
def unique(seq):
    record=dict(seq)
    need(len(seq)==len(record),'duplicate')
    return record
def fail(_):raise ValueError('nonfinite')
def read(b):return json.loads(b,object_pairs_hook=unique,parse_constant=fail)
def dump(x):return json.dumps(x,sort_keys=True,allow_nan=False,separators=(',',':')).encode()
def raw(f,n=500000):
    need(f.resolve()==f and f.is_file() and f.stat().st_size<=n,'input')
    b=f.read_bytes();need(len(b)<=n,'input')
    return b
def save(f,data):
    need(f.resolve()==f and not f.is_symlink(),'output')
    b=dump(data)
    with f.open('xb')as g:g.write(b);g.flush();os.fsync(g.fileno())
    need(raw(f)==b,'write')
    return sha(b)
def safe():
    d=L/'DISARM'
    need(d.is_file()and d.resolve()==d and not(L/'STOP').exists(),'watch')
    h=read(raw(L/'status.json',8*1024*1024));q=h['portfolio']
    need(h['mode']=='live'and h['paper']is False and h['fault_streak']==0 and len(h['workers'])==12 and
         all(q[k]is False for k in ('armed','connected','authorized','pending'))and not q['positions']
         and 0<=time.time()-h['at']<=90 and h['scans']and all(s['reference_only']is True and
           s['entered']is s['approved']is False and len(s['votes'])==12 for s in h['scans']),'state')
def request(endpoint,*,mints=(),maxb=8500000):
    safe()
    need(len(set(mints))==len(mints)<=8 and all(addr(x)and x not in (W,U)for x in mints))
    args={}
    if endpoint=='coins'and not mints:target=CG
    elif endpoint=='ids'and not mints:target=IDS
    elif endpoint=='jup'and mints:
        target=JUP;args={'params':{'query':','.join(mints)}}
    elif endpoint=='risk'and len(mints)==1:target=RC+mints[0]+'/report'
    elif endpoint=='bank'and mints:
        target=RPC
        args={'json':{'id':123,'jsonrpc':'2.0','method':'getMultipleAccounts','params':[list(mints),{'encoding':'base64','commitment':'finalized'}]}}
    else:raise ValueError('not supported')
    body=bytearray();value=None;digest=None
    begin=time.time()
    try:
        with httpx.Client(follow_redirects=False,trust_env=False,timeout=8.0)as c:
            with c.stream('POST'if endpoint=='bank'else'GET',target,**args)as response:
                status=str(response.status_code)
                if status=='200':
                    for part in response.iter_bytes(8192):
                        need(len(body)+len(part)<=maxb and time.time()-begin<=18,'response limit')
                        body.extend(part)
                    digest=sha(body)
                    value=read(body)
                    need(isinstance(value,(dict,list)),'response')
    except httpx.HTTPError as exc:status=type(exc).__name__
    except (ValueError,OverflowError,RecursionError,TypeError):status='invalid'
    return dict(status=status,start=begin,end=time.time(),digest=digest),value if status=='200'else None
