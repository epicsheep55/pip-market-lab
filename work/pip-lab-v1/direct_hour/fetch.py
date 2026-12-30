"""One public observation per explicit invocation. No participant, transaction or scheduler."""
from pathlib import Path
from hashlib import sha256
import sys,time,http.client,urllib.parse
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from prices import (must,encode,identity,clock,order,raw_json,Invalid,parse,SIZE_LIMIT,quote_valid,
                    positive,BPS,INPUT,DIGEST)
def now():return time.time_ns()//1000000
def digest(path):
    must(path==path.resolve()and path.is_file())
    return sha256(path.read_bytes()).hexdigest()
def save(path,obj):
    must(path.resolve()==path and path.parent==ROOT)
    with path.open('xb')as h:h.write(encode(obj))
    return digest(path)
def sources():
    identity()
    return dict(pool_set=DIGEST,sources={f:digest(ROOT/f)for f in (
        'Plan.md','Timing.md','prices.py','fetch.py','release.py','test.py')})
def guard(pin):
    p=ROOT/'Design.json'
    must(digest(p)==pin)
    z=raw_json(p.read_bytes())
    must(z['clock']<clock(0) and sources()==z['study'])
def one(label,rev,qty):
    m=identity()[0]
    src,dest=(label,'USDC')if rev else ('USDC',label)
    must(positive(qty)and (rev or qty==INPUT))
    return '/compute/swap-base-in?'+urllib.parse.urlencode(dict(
        inputMint=m[src],outputMint=m[dest],amount=qty,slippageBps=BPS,txVersion='V0'))
def read_one(label,rev,qty,start):
    from prices import date_ms
    con=http.client.HTTPSConnection('transaction-v1.raydium.io',timeout=4)
    try:
        con.request('GET',one(label,rev,qty),headers={'Accept':'application/json','Cache-Control':'no-cache'})
        res=con.getresponse()
        if 300<=res.status<400 or res.status in (401,402,403,407,418,429,451)or res.getheader('Retry-After')is not None:
            raise Invalid('denied')
        must(res.status==200,'http')
        must(res.headers.get_content_type()=='application/json','denied')
        must(res.getheader('Content-Encoding')in(None,'identity'))
        body=res.read(SIZE_LIMIT+1)
        stamp=now()
        at=date_ms(res.headers.get_all('Date',[]),res.headers.get_all('Age',[]),start,stamp)
        fields=parse(body,label,rev,qty)
        return dict(status='ok',got=stamp,server=at,**fields)
    finally:con.close()
def sample(k,older,request,epoch,mono,pause):
    finish=clock(k)+70000
    started=epoch()
    must(clock(k)<=started<finish)
    last=None;halt=False;postponed=False
    def pull(asset,rev,qty):
        nonlocal last,halt,postponed
        if qty is None:return dict(status='unpriced')
        must(positive(qty))
        if halt:return dict(status='stopped')
        if last is not None:
            wait=1.3-(mono()-last)
            if wait>0:pause(wait)
            if mono()-last < 1.25:
                raise Invalid('minimum interval')
        s=epoch()
        if s>finish-6000 or s<started or postponed:
            postponed=True
            return dict(status='overrun')
        last=mono()
        try:
            result=request(asset,rev,qty,s)
        except Invalid as e:
            status=str(e);halt=status=='denied'
            result=dict(status=status,got=epoch())
        except TimeoutError:result=dict(status='timeout',got=epoch())
        except Exception:result=dict(status='transport',got=epoch())
        row=dict(sent=s,in_qty=qty,**result)
        if row['got']>finish:
            postponed=True
            if not halt:row=dict(sent=s,in_qty=qty,status='timeout',got=row['got'])
        quote_valid(row)
        return row
    out={}
    for name in order(k):
        if k%2:
            qty=(older or {}).get(name,{}).get('buy',{}).get('minimum')
            out[name]={'later':pull(name,True,qty)}
        else:
            buy=pull(name,False,INPUT)
            out[name]=dict(buy=buy,immediate=pull(name,True,buy.get('minimum')))
    return dict(start=started,end=epoch(),halt=halt,observations=out)
def permitted(rows):
    return all((not r['halt']) if r is not None else not (ROOT/f'Opened-{i:02}.json').exists() for i,r in enumerate(rows))
def take(k,pin,hashes):
    import release as checks
    guard(pin)
    must(len(hashes)==k and clock(k)<=now()<clock(k)+70000)
    file=ROOT/f'Part-{k:02}.json'
    marker=ROOT/f'Opened-{k:02}.json'
    must(not file.exists() and not marker.exists())
    prior=checks.previous(pin,hashes)
    must(permitted(prior))
    old=prior[-1]['observations'] if k%2 and prior[-1]else None
    token=save(marker,dict(pin=pin,at=now(),index=k))
    row=sample(k,old,read_one,now,time.monotonic,time.sleep)
    guard(pin)
    value=dict(index=k,token=token,pin=pin,previous=(hashes[-1] if k%2 else None),**row)
    checks.valid(value,k,pin,hashes,old)
    stamp=save(file,value)
    print('part',k,stamp,'halt',row['halt'])
    for name,v in row['observations'].items():
        print(name,*[a.get('path',a['status'])for a in v.values()])
if __name__=='__main__':
    must(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    args=sys.argv[1:]
    if args==['seal']:
        must(now()<clock(0))
        print('design',save(ROOT/'Design.json',dict(clock=now(),study=sources())))
    else:
        must(args and args[0]=='observe' and len(args)>=3)
        take(int(args[1]),args[2],args[3:])
