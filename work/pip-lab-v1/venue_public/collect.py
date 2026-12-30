"""One bounded, public historical archive. No order or account endpoints."""
import sys, pathlib, datetime as dt, urllib.parse, time, json, http.client, hashlib, decimal, re
HERE=pathlib.Path(__file__).resolve().parent
LAB=HERE.parent
H=3600
SYMS='BNB BTC ETH SOL TAO XRP ZEC'.split()
BEGIN=1753401600
END=1798416000
SIZE=1000000
HOST='api.kucoin.com'
SCHEMA='epoch,open,high,low,close,volume,turnover\n'
UTC=dt.timezone.utc
FILESET=('collect.py','Plan.md','tests.py')
def need(b,msg='bad source'):
    if not b: raise ValueError(msg)
def sha(blob):return hashlib.sha256(blob).hexdigest()
def ms():return time.time_ns()//10**6
def enc(obj):return (json.dumps(obj,allow_nan=False,ensure_ascii=True,sort_keys=True,separators=(',',':'))+'\n').encode('ascii')
def read(path):
    need(path.is_file() and path.resolve()==path and path.is_relative_to(LAB))
    return path.read_bytes()
def output(path,blob):
    need(HERE in path.parents and path.resolve()==path,'target')
    with path.open('xb') as out:out.write(blob)
    need(read(path)==blob,'changed')
    return sha(blob)
def job(sym,i):
    need(type(i)==int and 0<=i<9 and sym in SYMS)
    a=BEGIN+1440*H*i
    b=min(a+1440*H,END)
    return {'symbol':sym,'page':i,'start':a,'stop':b,'path':'/api/v1/market/candles?'+urllib.parse.urlencode(
        dict(symbol=sym+'-USDT',type='1hour',startAt=a,endAt=b-1))}
def requests():
    return [job(s,i)for i in range(9)for s in SYMS]
def basename(w):
    return w['symbol']+'-'+str(w['page'])+'.json'
def unpack(blob):
    def distinct(items):
        d=dict(items)
        need(len(d)==len(items),'duplicate key')
        return d
    def bad(x):raise ValueError('nonfinite')
    return json.loads(blob.decode('utf8'),object_pairs_hook=distinct,parse_constant=bad)
def pages(blob):
    obj=unpack(blob)
    need(isinstance(obj,dict)and obj.get('code')=='200000' and isinstance(obj.get('data'),list),'API response')
    return obj['data']
def validated(w,raw):
    need(len(raw)<=1500,'page size')
    rows=[]
    for j,r in enumerate(raw):
        flag='row %d '%j
        need(type(r)is list and len(r)==7 and all(type(x)is str for x in r),flag+'fields')
        epoch,o,c,h,l,v,q=r
        need(re.fullmatch('[0-9]{10}',epoch),flag+'time format')
        t=int(epoch)
        need(t%H==0 and w['start']<=t<w['stop'],flag+'time bounds')
        for col,s in enumerate(r[1:]):
            need(len(s)<=72 and re.fullmatch(r'[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]{1,3})?',s),flag+'number '+str(1+col))
        O,C,HIGH,L,V,Q=map(decimal.Decimal,r[1:])
        need(0<L<=min(O,C) and max(O,C)<=HIGH,flag+'price range')
        need(V>0 and Q>0,flag+'volume or turnover')
        rows.append((epoch,o,h,l,c,v,q))
    if len(rows)>1:
        inc=rows[1][0]>rows[0][0]
        need(all(x[0]<y[0]if inc else x[0]>y[0]for x,y in zip(rows,rows[1:])),'monotonicity')
        if not inc:rows.reverse()
    return rows
def tocsv(rows):
    need(all(x[0]<y[0] for x,y in zip(rows,rows[1:])),'cross-page order')
    return (SCHEMA+''.join(','.join(r)+'\n'for r in rows)).encode('ascii')
def readpage(w):
    b=b'';status=None;date=None;err=None;state='stopped';rows=[]
    con=http.client.HTTPSConnection(HOST,timeout=12)
    t=ms()
    try:
        con.request('GET',w['path'],headers={'Accept':'application/json','Accept-Encoding':'identity'})
        res=con.getresponse()
        status=res.status
        z=res.headers.get_all('Date',[])
        if len(z)==1 and len(z[0])<=42 and re.fullmatch(r'[0-9a-zA-Z,: ]+',z[0]): date=z[0]
        b=res.read(SIZE+1)
        need(res.status==200,'http')
        need(not any(res.getheader(h) is not None for h in ('Retry-After','Location','WWW-Authenticate')),'response restriction')
        need(res.getheader('Content-Encoding')in(None,'identity') and res.headers.get_content_type()=='application/json','unexpected content')
        need(0<len(b)<=SIZE,'too large or empty')
        lengths=res.headers.get_all('Content-Length',[])
        need(not lengths or (len(lengths)==1 and lengths[0].strip()==str(len(b)) and
            res.getheader('Transfer-Encoding') is None),'content length')
        raw=pages(b)
        try:
            rows=validated(w,raw)
            state='ok'
        except ValueError as exc:
            state='invalid'
            err=str(exc)
    except (OSError,http.client.HTTPException):err='transport'
    except (UnicodeError,json.JSONDecodeError,RecursionError):err='response type'
    except ValueError as exc:err=str(exc)
    finally:con.close()
    rec={**w,'sent':t,'received':ms(),'date':date,'status':status,'bytes':len(b),
         'digest':sha(b)if b else None,'state':state,'error':err,'rows':len(rows)}
    return rec,b,rows
def sourcefiles():
    return {n:sha(read(HERE/n)) for n in FILESET}
def check_seal(pin):
    b=read(HERE/'Freeze.json')
    need(sha(b)==pin,'pin')
    s=unpack(b)
    need(enc(s)==b and s['files']==sourcefiles()and s['time']<=ms(),'changed source')
    for f,d in s['protocols'].items():need(sha(read(LAB/f))==d,'changed protocol')
    return s
def freeze(args):
    need(ms()>=END*1000 and not (HERE/'Started.json').exists(),'timing')
    refs={}
    for path in args:
        need(re.fullmatch(r'teams/[A-Za-z0-9_./-]+',path)and '..'not in path,'protocol path')
        need(path not in refs,'duplicate protocol')
        refs[path]=sha(read(LAB/path))
    for family in ('quantity_hold','income_retest'):
        need(sum(x.startswith('teams/'+family+'/')for x in args)>=2,'missing comparison seal')
    doc=dict(time=ms(),files=sourcefiles(),protocols=refs)
    print('frozen',output(HERE/'Freeze.json',enc(doc)))
def fetch(pin):
    check_seal(pin)
    need(ms()>=END*1000,'period still open')
    need(not any((HERE/k).exists()for k in ('raw','records','Started.json','Manifest.json')),'one attempt')
    output(HERE/'Started.json',enc({'seal':pin,'time':ms()}))
    for d in ('raw','records'):(HERE/d).mkdir()
    ids={};allrows={s:[]for s in SYMS};stopped=False;last=None
    for w in requests():
        if last is not None:
            gap=(last+1600-ms())/1000
            if gap>0:time.sleep(gap)
            need(ms()>=last+1250,'spacing')
        rec,b,rows=readpage(w)
        last=rec['sent']
        name=basename(w)
        if rec['state']!='stopped':output(HERE/'raw'/name,b)
        ids[name]=output(HERE/'records'/name,enc(rec))
        allrows[w['symbol']].extend(rows)
        print(name,rec['status'],rec['state'],rec['rows'],rec['error'],flush=True)
        if rec['state']=='stopped':
            stopped=True
            break
    check_seal(pin)
    manifest={'seal':pin,'records':ids,'files':{s+'.csv':output(HERE/(s+'.csv'),tocsv(v))for s,v in allrows.items()},
              'missing':{s:(END-BEGIN)//H-len(v)for s,v in allrows.items()},'stopped':stopped,'calls':len(ids)}
    print('manifest',output(HERE/'Manifest.json',enc(manifest)),manifest['missing'],stopped)
def review(pin):
    b=read(HERE/'Manifest.json')
    need(sha(b)==pin)
    m=unpack(b)
    check_seal(m['seal'])
    first=unpack(read(HERE/'Started.json'))
    need(first['seal']==m['seal']and enc(m)==b)
    allrows={s:[]for s in SYMS};stopped=False;last=first['time']-1250
    ids={};saved=[]
    for w in requests():
        name=basename(w);rp=HERE/'records'/name;path=HERE/'raw'/name
        blob=read(rp);r=unpack(blob)
        need(enc(r)==blob and all(r[k]==v for k,v in w.items())and r['received']>=r['sent']>=last+1250,'record')
        ids[name]=sha(blob)
        last=r['sent']
        if r['state']=='stopped':
            need(not path.exists()and r['error'] and r['rows']==0,'bad stop')
            stopped=True
            break
        raw=read(path);saved.append(name)
        need(r['status']==200 and sha(raw)==r['digest'] and len(raw)==r['bytes'],'response')
        items=pages(raw)
        try:rows=validated(w,items)
        except ValueError as exc:
            need(r['state']=='invalid' and r['error']==str(exc) and r['rows']==0,'invalid diagnosis')
        else:
            need(r['state']=='ok' and r['rows']==len(rows) and r['error'] is None,'ok count')
            allrows[w['symbol']].extend(rows)
    need(set(ids)=={p.name for p in (HERE/'records').iterdir()} and set(saved)=={p.name for p in (HERE/'raw').iterdir()})
    need(ids==m['records'] and m['stopped']==stopped and m['calls']==len(ids),'receipts')
    for s,a in allrows.items():
        raw=read(HERE/(s+'.csv'))
        need(tocsv(a)==raw and m['files'][s+'.csv']==sha(raw) and m['missing'][s]==(END-BEGIN)//H-len(a),'csv')
    print('checked',len(ids),stopped,m['missing'])
if __name__=='__main__':
    need(__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    cmd,*params=sys.argv[1:]
    if cmd=='freeze':freeze(params)
    elif cmd=='collect'and len(params)==1:fetch(params[0])
    elif cmd=='check'and len(params)==1:review(params[0])
    else:raise ValueError('explicit stage required')
