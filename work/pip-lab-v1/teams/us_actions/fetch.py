"""Only public DoltHub v2 read-only GETs. No auth, proxy, redirects or retry."""
from pathlib import Path
import hashlib,datetime,http.client,time,sys,json,re,urllib.parse,email.utils

HOME=Path(__file__).resolve().parent
RAW=HOME/'public'
HOST='www.dolthub.com'
ROOT='/api/v2/databases/post-no-preference/stocks'
MAX_SIZE=1_250_000  # cap every response including unsuccessful ones
MAX_READS=34
SPACE=3
def require(v,name='refused'):
    if not v:raise ValueError(name)
def now():return time.time_ns()//1_000_000
def sha(b):return hashlib.sha256(b).hexdigest()
def encode(o):return (json.dumps(o,allow_nan=False,sort_keys=True,separators=(',',':'))+'\n').encode()
def only(items):
    v=dict(items)
    require(len(v)==len(items),'duplicate')
    return v
def fail(_):raise ValueError('invalid')
def unpack(s):return json.loads(s.decode('utf-8'),object_pairs_hook=only,parse_constant=fail)
def get(p):
    require(p.is_file() and p==p.resolve() and HOME in p.parents,'source')
    return p.read_bytes()
def write(p,b):
    require(p==p.resolve() and HOME in p.parents,'output')
    with p.open('xb') as f:f.write(b)
    require(b==get(p),'changed')
    return sha(b)
def read(ident,pin=None,sql=None):
    require(re.fullmatch('[a-z][a-z0-9_]{1,30}',ident))
    RAW.mkdir(exist_ok=True)
    require(RAW.resolve()==RAW)
    stamps=list(RAW.glob('*.start'))
    records=list(RAW.glob('*.record'))
    require({p.stem for p in records}=={p.stem for p in stamps},'incomplete')
    require(len(stamps)<MAX_READS,'max reads')
    last=0
    for p in records:
        o=unpack(get(p))
        require(o['approved'] and o['end']>=o['start'],'previous failure')
        require(sha(get(p.with_suffix('.json')))==o['sha256'],'digest')
        last=max(last,o['end'])
    pause=last+SPACE*1000-now()
    if pause>0:time.sleep(pause/1000)
    require(now()>=last+SPACE*1000,'pacing')
    if ident=='branches':
        require(not stamps and pin is None and sql is None)
        path=ROOT+'/branches'
    else:
        require(re.fullmatch('[0-9a-v]{32}',pin),'pin')
        require(sql.startswith('SELECT ') and ';'not in sql,'read')
        path=ROOT+'/sql?'+urllib.parse.urlencode({'ref':pin,'q':sql,'limit':1000},quote_via=urllib.parse.quote)
    rec=dict(start=now(),path=path,host=HOST,code=None,approved=False,error=None)
    write(RAW/(ident+'.start'),encode(rec))
    con=http.client.HTTPSConnection(HOST,timeout=30)
    b=b''
    try:
        con.request('GET',path,headers={'Accept':'application/json','Accept-Encoding':'identity','User-Agent':'Pip-public-data-research/1.0'})
        r=con.getresponse()
        rec['code']=r.status
        b=r.read(MAX_SIZE+1)
        require(r.status==200,'http')
        require(not any(r.getheader(k) is not None for k in ['Location','WWW-Authenticate','Retry-After']),'restricted')
        require(r.headers.get_content_type()=='application/json','mime')
        require(r.getheader('Content-Encoding')in(None,'identity') and 0<len(b)<=MAX_SIZE,'size')
        n=r.headers.get_all('Content-Length',[])
        require(not n or (n==[str(len(b))] and not r.getheader('Transfer-Encoding')),'length')
        o=unpack(b)
        require(type(o) is dict and 'error'not in o and 'errors'not in o,'envelope')
        if ident!='branches':
            data=o.get('data',o)
            require(type(data) is dict and data.get('status')=='success' and type(data.get('rows')) is list,'query')
        rec['approved']=True
    except (ValueError,OSError,http.client.HTTPException,UnicodeError,RecursionError) as e:
        rec['error']=str(e) if type(e)==ValueError and len(str(e))<=16 else type(e).__name__
    finally:
        con.close()
    rec.update(end=now(),nbytes=len(b),sha256=sha(b))
    if rec['approved']:write(RAW/(ident+'.json'),b)
    digest=write(RAW/(ident+'.record'),encode(rec))
    print(ident,rec['approved'],rec['code'],len(b),rec['error'],digest,flush=True)
    require(rec['approved'],'stopped, no retries')
    return o

if __name__=='__main__':
    require(sys.dont_write_bytecode and sys.flags.no_site and sys.flags.isolated and sys.version_info[:2]==(3,12))
    require(sys.argv[1:]==['branches'])
    o=read('branches')
    print(list(o), type(o.get('data')).__name__)
    print(str(o)[:375])
