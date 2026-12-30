"""Independent, price-only benchmark. No private API, order placement or wallet operation."""
from packets import *
from collect import open_state
from urllib.parse import urlencode
import httpx
MAJORS=['BTC','ETH','SOL']
STAKE=D('.723662')
URL='https://data-api.binance.vision/api/v3/klines'
def manifest():
    return {p:digest(ROOT/p)for p in ('locked.json','benchmark.md','benchmark.py','test_bench.py')}
def confirm():
    a,b=certificates()
    s=load(ROOT/'bench_lock.json')
    check(s['at']<START and s['files']==manifest())
    return a['when']
def fmt_range(currency,which):
    check(currency in MAJORS and which in STOPS)
    left=START-61*S if which=='a' else MID
    right=STOPS[which]
    return dict(symbol=currency+'USDC',interval='5m',startTime=left*1000,endTime=right*1000-1,limit=(right-left)//S)
def decode(rows,bounds):
    check(type(rows)is list and len(rows)<=bounds['limit'])
    result={};prev=0
    for r in rows:
        check(type(r)is list and len(r)==12)
        t=r[0]
        check(type(t)is int and t%(1000*S)==0 and bounds['startTime']<=t<=bounds['endTime']and
          t>prev and type(r[6])is int and t+1000*S-1==r[6] and type(r[8])is int and r[8]>=0)
        prev=t
        a,h,l,c,v,q=(float(r[i]) for i in (1,2,3,4,5,7))
        check(all(math.isfinite(n) for n in (a,h,l,c,v,q))and 0<l<=min(a,c)<=max(a,c)<=h and min(v,q)>=0)
        if min(v,q)==0 or not r[8]:continue
        check(.99999*l<=q/v<=1.00001*h)
        result[t//1000]=a,h,l,c,q
    return result
def fetch(which):
    when=confirm()
    check(time.time()>STOPS[which]+30 and open_state(when))
    logs=ROOT/'benchlog.jsonl'
    for name in MAJORS:
        key=which+'-'+name
        path=ROOT/(key+'.json')
        if path.exists():continue
        seen=[json.loads(v)for v in logs.read_bytes().splitlines()]if logs.exists()else[]
        if any(row['code']in('401','403','418','451')or time.time()<row['until']for row in seen):return
        if sum(row['key']==key for row in seen)>=2:continue
        if seen:time.sleep(2.5)
        check(open_state(when))
        p=fmt_range(name,which);code='failed';pause=0
        try:
            with httpx.Client(timeout=8.0,trust_env=False,follow_redirects=False)as c:
                result=c.get(URL,params=p,headers={'Accept':'application/json'})
            code=str(result.status_code)
            if code=='429':
                pause=max(1800,int(result.headers.get('Retry-After','1800')))
            if code=='200':
                check(len(result.content)<200000 and result.request.url==httpx.URL(URL+'?'+urlencode(p)))
                rows=result.json()
                validate=decode(rows,p)
                check(validate,'missing prices')
                save(path,dict(at=time.time(),params=p,rows=rows))
                print('Bars',len(validate),'of',p['limit'])
        except (TypeError,ValueError,KeyError,OverflowError,httpx.HTTPError,OSError)as e:
            if code=='429':pause=max(pause,1800)
            else:code=type(e).__name__
        print(key,code,flush=True)
        with logs.open('ab')as f:f.write(json.dumps(dict(at=time.time(),key=key,code=code,until=time.time()+pause if pause else 0)).encode()+b'\n')
        if code in ('401','403','418','429','451'):return
def major_tape(which):
    q={k:{}for k in MAJORS};log={}
    for half in ('a','b')if which=='b'else('a',):
        for k in MAJORS:
            p=fmt_range(k,half)
            file=ROOT/(half+'-'+k+'.json')
            if not file.exists():
                log[file.name]=dict(missing=p['limit'])
                continue
            raw=load(file)
            check(p==raw['params'] and STOPS[half]<=raw['at']<=time.time()+3)
            data=decode(raw['rows'],p)
            check(not set(q[k])&set(data))
            q[k].update(data)
            log[file.name]=dict(count=len(data),missing=p['limit']-len(data),sha256=digest(file))
    return q,log
def passive(q,right):
    first=START+S
    def info(t,i):return D(str(q[t][i]))if t in q else None
    x=info(first,0);m=info(MID-S,3);z=info(right-S,3)
    def ratio(a,b):return float(b/a-1)if a and b else None
    diff=ratio(x,z)
    seq=[x]+[info(t,3)for t in range(first,right,S)]
    dd=None
    if all(seq):
        peak=seq[0];dd=D('0')
        for price in seq:peak=max(price,peak);dd=max(dd,1-price/peak)
    return dict(a=ratio(x,m),b=ratio(m,z)if right>MID else None,total=diff,
          breakeven=float(1-x/z)if x and z and z>=x else None,
          gross=float((z/x-1)*STAKE)if x and z else None,dd=float(dd)if dd is not None else None,missing=seq.count(None))
def isolated(q,rows,name):
    trades=[];unresolved=None;free={};skipped=0
    for row in rows:
        t=row['at'];k=row['pick'][name]
        if not k:continue
        if t<free.get(k,0):skipped+=1;continue
        bars=q[k];begin=t+S
        done=False
        for at in range(begin,begin+3*S,S):
            if at not in bars:break
            op,h,l,c,_=bars[at]
            if at==begin:entry=D(str(op))
            stop=D(str(l))<=entry*D('.85')
            if stop or at==begin+2*S:
                ratio=D(str(l if stop else c))/entry
                trades.append(dict(at=t,asset=k,end=at+S,stopped=stop,raw=float(ratio-1),gross=float(STAKE*(ratio-1)),
                   low=float(STAKE*(ratio*D('.998')-1)),same=float(STAKE*(ratio*GROSS-1)-2*FEE*SOL)))
                free[k]=at+2*S
                done=True
                break
        if not done:
            unresolved={'at':t,'asset':k}
            break
    return dict(rule=name,exits=len(trades),skipped=skipped,unresolved=unresolved,marks=trades,
           rising=sum(x['raw']>0 for x in trades),mean=statistics.mean(x['raw']for x in trades)if trades else None,
           **{k:sum(x[k]for x in trades)for k in ('gross','low','same')})
def result(which):
    confirm()
    frozen=load(ROOT/('prices-'+which+'.json'))
    pools,checklog=tape(which)
    check(checklog==frozen['sources'])
    majors,log=major_tape(which)
    aset={k:dict(mint=k)for k in MAJORS}
    engine=machine.engine()
    newrows=[]
    for i,t in enumerate(range(START,STOPS[which],SPAN)):
        f={k:factors(majors[k],t,engine)for k in MAJORS}
        newrows.append(dict(at=t,features=f,pick=pick(f,aset,i)))
    data=dict(market=log,decisions=newrows,groups={})
    for label,q,rows in [('established',majors,newrows),('launch',pools,frozen['rows'])]:
        moves={k:passive(z,STOPS[which])for k,z in q.items()}
        out=[isolated(q,rows,n)for n in ORDER]
        data['groups'][label]=dict(passive=moves,rules=out,missing=sum(a['why']=='missing'for row in rows for a in row['features'].values()))
        print(label,[(k,None if v['total']is None else round(100*v['total'],2))for k,v in moves.items()])
        print([(x['rule'],x['exits'],round(x['low'],4),bool(x['unresolved']))for x in out])
    if which=='b':
        first=load(ROOT/'bench-a.json')
        check(newrows[:32]==first['decisions']and all(log.get(k)==v for k,v in first['market'].items()))
        for label,obj in data['groups'].items():
            for r0,r1 in zip(first['groups'][label]['rules'],obj['rules'],strict=True):
                check(r0['marks']==[i for i in r1['marks'] if i['at']<MID])
    print(save(ROOT/('bench-'+which+'.json'),data))
if __name__=='__main__':
    if sys.argv[1]=='freeze':
        certificates();check(time.time()<START)
        print(save(ROOT/'bench_lock.json',dict(at=time.time(),files=manifest())))
        confirm()
        for k in ('bench_lock.json','benchmark.md'):output(k,(ROOT/k).read_bytes())
    elif sys.argv[1]=='fetch':fetch(sys.argv[2])
    else:result(sys.argv[1])
