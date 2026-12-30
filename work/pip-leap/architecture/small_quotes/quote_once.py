"""One manually invoked public pricing observation. No wallet APIs or transaction parameters."""
from records import *
from email.utils import parsedate_to_datetime
import httpx,sys
LIVE=HERE.parents[3]/'outputs/crypto_consensus/runtime/mainnet'
HEALTH={'mode':'watch-only','healthy':True,'guardian_fresh':True,'supervisor_fresh':True,
        'workers_online':12,'workers_with_recent_ballots':12}
def attestation(code,now):
    if code=='skip':return False
    try:
        check(type(code)is str and len(code)<=704 and re.fullmatch('[0-9a-f]+',code),'attestation')
        h=parse(bytes.fromhex(code))
        check(set(h)==set(HEALTH)|{'checked_at'}and finite(h['checked_at'])and 0<=now-h['checked_at']<=15,'attestation')
        return all(type(h[k])is type(v) and h[k]==v for k,v in HEALTH.items())
    except (TypeError,ValueError,OverflowError):return False
def quiet(need):
    # Only local status flags and scanner timing, no keys or wallet calls.
    try:
        halt(LIVE.resolve()==LIVE and (LIVE/'DISARM').is_file() and not (LIVE/'DISARM').is_symlink()
             and not (LIVE/'STOP').exists(),'session changed')
        s=parse(safe(LIVE/'status.json',8*1024*1024))
        v=s['portfolio']
        halt(s['mode']==v['mode']=='live' and s['paper']is False and v['positions']==[]
           and all(v[k]is False for k in ('armed','connected','pending','authorized')),'session changed')
        rows=s['scans']
        halt(type(rows)is list and all(r['approved']is False and r['entered']is False for r in rows),'order seen')
        now=time.time()
        if s['phase']!='watching' or s['fault_streak']!=0 or s.get('risk_outage')is not False or s.get('feed_outages',True):return False
        workers=s['workers']
        return (type(workers)is dict and len(workers)==12 and bool(rows)
            and all(len(r['votes'])==12 and r['cycle']==s['cycle']for r in rows)
            and all(w['state']=='ready' and 0<=now-w['heartbeat']<12 and 0<=now-w['last_at']<50 for w in workers.values())
            and 4<now-s['at']<27 and s['next_scan_at']-now>need)
    except Stop:raise
    except (KeyError,TypeError,ValueError,OverflowError,RecursionError,OSError):return False
def client():
    return httpx.Client(timeout=4,trust_env=False,follow_redirects=False,
        headers={'Accept':'application/json','Cache-Control':'no-cache','Accept-Encoding':'identity'})
def get_quote(net,i,action,amount,window,book):
    req=params(i,action,amount)
    net.cookies.clear()
    start=time.time()
    is_second=bool(book['sent'])
    check(window<=start<window+120 and window+120-start>5,'window too short')
    if is_second:
        first=book['sent'][0]
        check(start-first<=13 and start-book['legs'][0]['end']>=3,'pair spacing')
    book['sent'].append(start)
    with net.stream('GET',URL,params=req)as resp:
        code=resp.status_code
        halt(not 300<=code<500 and 'location'not in resp.headers and 'retry-after'not in resp.headers,'access restricted')
        check(code==200,'unavailable')
        halt(resp.headers.get('content-type','').split(';')[0].strip().lower()=='application/json'
             and resp.headers.get('content-encoding','identity').lower()=='identity','unknown response')
        n=resp.headers.get('content-length')
        halt(n is None or n.isdecimal()and len(n)<9 and int(n)<=131072,'size')
        data=bytearray()
        for chunk in resp.iter_raw():
            halt(len(data)+len(chunk)<=131072,'size')
            data.extend(chunk)
            check(0<=time.time()-start<=5,'elapsed')
        end=time.time()
        body=bytes(data)
        try:q=normalize(body,i,action,amount)
        except (json.JSONDecodeError,UnicodeError,RecursionError):raise Stop('unknown response')from None
        except Invalid as e:
            if str(e)in ('duplicate','response','invalid constant','payload'):raise Stop('unknown response')from None
            raise
        try:
            dt=parsedate_to_datetime(resp.headers['Date'])
            check(dt.tzinfo is not None,'date')
            date=dt.timestamp()
        except (KeyError,ValueError,TypeError,OverflowError,OSError):raise Invalid('date')from None
        check(start<=end<window+120 and end-start<=5 and finite(date) and -4<=end-date<=8,'stale')
        if is_second:check(end-first<=18,'pair expired')
        leg=dict(q=q,end=end,date=date,hash=sha(body))
    book['legs'].append(leg)
    check(q['eligible'],'impact above cap')
    return q['floor']
def price(i,stage,pin,book):
    t=slot(i,stage)
    halt((LIVE/'DISARM').is_file()and not (LIVE/'STOP').exists(),'session changed')
    check(book['attested'],'no scanner attestation')
    first=stage=='open'
    amount=PRINCIPAL
    if not first:
        parent=load(i,'open',pin)
        check(parent and parent['state']!='halted'and parent['legs']and parent['legs'][0]['q']['eligible'],'no eligible purchase')
        amount=parent['legs'][0]['q']['floor']
    need=14 if first else 6
    with client() as net:
        while True:
            check(t<=time.time()<t+120-need,'no idle interval')
            if quiet(need):break
            time.sleep(1)
        lot=get_quote(net,i,'buy'if first else'later',amount,t,book)
        if first:
            time.sleep(3.05)
            check(quiet(6),'idle interval ended')
            get_quote(net,i,'initial',lot,t,book)
def record(i,stage,pin,code):
    t=slot(i,stage)
    permitted(i,stage,pin)
    now=time.time()
    check(t<=now<t+120,'outside window')
    good=attestation(code,now)
    digest=once(filename(i,stage,True),dict(index=i,stage=stage,started=now,pin=pin))
    book=dict(start=digest,attested=good,legs=[],sent=[],state='missing',reason='no observation')
    try:
        halt(code!='stop','session changed')
        price(i,stage,pin,book)
        book.update(state='closed',reason='priced')
    except Stop as e:book.update(state='halted',reason=str(e))
    except Invalid as e:book['reason']=str(e)
    except httpx.TransportError:book['reason']='connection failed'
    except Exception:book.update(state='halted',reason='local error')
    check(book['reason']in REASONS,'reason')
    book['when']=time.time()
    result=once(filename(i,stage),book)
    check(load(i,stage,pin)==book,'receipt')
    print(i,stage,COINS[i],book['state'],book['reason'],len(book['sent']),result)
    return book
if __name__=='__main__':
    try:
        check(len(sys.argv)==5)
        k,s,p,h=sys.argv[1:]
        record(int(k),s,p,h)
    except Exception:
        print('Observation refused. Check receipts offline before any further reading.')
        raise SystemExit(2)from None
