"""Manual public data collector, two starts. No orders, credentials or background workers."""
from pathlib import Path
import sys,time,hashlib,io,csv,re,json,math,os
ROOT=Path(__file__).resolve().parent.parent
HERE=ROOT/'field'
sys.path.insert(0,str(ROOT/'engine'))
import tape,rules
from urllib.parse import urlencode
from decimal import Decimal as D
from datetime import datetime,timezone
from tape import ok,sha,get,write,canon
STUDY='a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0'
A=tape.SYMS;B=tape.ECO
GROUPS={'majors':A,'solana':B}
COINS=A+B
SITE='https://data-api.binance.vision/api/v3/'
START=int(datetime(2026,12,27,21,tzinfo=timezone.utc).timestamp())
DAY=86400
OFFSETS={'a':(START+480,START+3000),'b':(START+21600+1470,START+21600+2279)}
for i in range(4):
    t=START+3900+i*21600
    OFFSETS[str(i)]=(t,t+120)
FILES=['Field.md','sample.py','test_sample.py']
def spec():
    p=get(ROOT/'protocol.json')
    ok(sha(p)==STUDY)
    fixed=json.loads(p)['data']
    for n in ('rules.py','tape.py'):
        ok(sha(get(ROOT/'engine'/n))==fixed['rules'][n])
    return dict(parent=STUDY,code={n:sha(get(HERE/n))for n in FILES},windows=OFFSETS,symbols=COINS,
                mood=sha(get(ROOT/'teams/mood/alternative-me-fng.json')))
def validnum(s):
    ok(type(s)is str and re.fullmatch(r'[0-9]{1,20}(?:\.[0-9]{1,16})?',s))
    return D(s)
def parse_bars(rows,asof):
    ok(type(rows)is list and len(rows)==168,'history length')
    history=[]
    for i,c in enumerate(rows):
        ok(type(c)is list and len(c)==12)
        t=asof-(168-i)*3600
        ok(type(c[0])is int and c[0]==t*1000 and type(c[6])is int and c[6]==(t+3600)*1000-1,'candle timestamp')
        o,h,l,c1,v,q,bt,b=map(validnum,[c[k]for k in (1,2,3,4,5,7,9,10)])
        n=c[8]
        ok(0<l<=min(o,c1)<=max(o,c1)<=h and min(v,q)>0 and 0<=bt<=v and 0<=b<=q and type(n)is int and n>0,'bar missing or invalid')
        history.append(tuple(map(float,(o,h,l,c1,q,n,b))))
    return rules.row(history)
def mood(asof):
    d=asof//86400*86400-86400
    raw=json.loads(get(ROOT/'teams/mood/alternative-me-fng.json'))
    matches=[int(r['value'])for r in raw['data']if int(r['timestamp'])==d]
    return matches[0]if len(matches)==1 and 0<=matches[0]<=100 else None
def select(data,asof):
    out={}
    for g,syms in GROUPS.items():
        vs=[data.get(k)for k in syms]
        ranks=[rules.pick(a,vs,syms,mood(asof))for a in range(1,13)]
        out[g]=[syms[j] if j is not None else None for j in ranks]
    return out
def parse_quote(row,received):
    t=row['closeTime']
    ok(type(t)is int and -1<=received-t/1000<=90,'time')
    bid,ask,bq,aq=map(validnum,(row[k]for k in ('bidPrice','askPrice','bidQty','askQty')))
    ok(0<bid<ask and min(bq,aq)>0,'price')
    return [t,str(bid),str(ask),str(bq),str(aq)]
def min_order(r):
    symbol=r['symbol']
    ok(symbol in COINS and r['baseAsset']==symbol[:-4] and r['quoteAsset']==symbol[-4:])
    ok(r['status']=='TRADING'and r['isSpotTradingAllowed'] is True and 'LIMIT'in r['orderTypes'])
    values=[validnum(q['minNotional'])for q in r['filters']if q['filterType']in ('NOTIONAL','MIN_NOTIONAL')]
    ok(len(values)==1 and values[0]>0)
    return str(values[0])
class Halt(RuntimeError):pass
def clean(b):
    def pairs(items):
        d={}
        for k,val in items:
            ok(k not in d)
            d[k]=val
        return d
    return json.loads(b,object_pairs_hook=pairs,parse_constant=lambda x:ok(False))
def read(client,endpoint,args,close,trail):
    ok(endpoint in ('exchangeInfo','klines','ticker/24hr'))
    if time.time()+9>=close:raise Halt('window closed')
    start=time.time()
    rec=dict(at=start,method=endpoint)
    trail.append(rec)
    with client.stream('GET',SITE+endpoint+'?'+urlencode(args))as res:
        rec['status']=res.status_code
        if res.status_code in (418,429,403,451):
            rec['retry']=str(res.headers.get('retry-after',''))[:18]
            raise Halt('provider limit')
        if res.status_code!=200:raise Halt('provider unavailable')
        if int(res.headers.get('x-mbx-used-weight-1m','0'))>1200:raise Halt('request budget')
        payload=bytearray()
        for s in res.iter_bytes(16384):
            payload.extend(s)
            if len(payload)>1_000_000:raise Halt('size')
        done=time.time()
        ok(start<=done<close and done-start<=9,'late')
        rec.update(end=done,digest=sha(payload))
        return clean(bytes(payload)),done
def unique_rows(seq):
    ok(isinstance(seq,list))
    named={v['symbol']:v for v in seq}
    ok(len(named)==len(seq)and set(named)<=set(COINS))
    return named
def request(stage,pin):
    # Exactly one bounded manual batch. A partial record remains partial.
    t0,t1=OFFSETS[stage]
    ok(time.time()>=t0 and time.time()<t1-12,'outside window')
    for key in OFFSETS:
        if key==stage:continue
        p=HERE/(key+'.json')
        b=HERE/('began-'+key+'.json')
        if b.exists():
            ok(p.exists()and not clean(get(p))['halt'],'not clear to continue')
    import httpx
    path=HERE/(stage+'.json')
    began=HERE/('began-'+stage+'.json')
    ok(not path.exists()and not began.exists())
    write(began,canon(dict(at=time.time(),stage=stage,plan=pin)))
    result=dict(stage=stage,plan=pin,attempts=[],halt=False,notes={})
    symbols=json.dumps(COINS,separators=(',',':'))
    try:
        with httpx.Client(timeout=6,follow_redirects=False,trust_env=False,
                          headers={'User-Agent':'PipMarketStudy/1.0','Accept':'application/json'})as c:
            fetch=lambda route,args:read(c,route,args,t1,result['attempts'])
            if stage in ('a','b'):
                asof=START+21600*int(stage=='b')
                values={};samples={}
                result.update(asof=asof,mood=mood(asof),bars=samples)
                for symbol in COINS:
                    rows,_=fetch('klines',dict(symbol=symbol,interval='1h',limit=168,
                                startTime=(asof-168*3600)*1000,endTime=asof*1000-1))
                    samples[symbol]=rows
                    try:values[symbol]=parse_bars(rows,asof)
                    except (ValueError,TypeError,KeyError):result['notes'][symbol]='no full active week'
                    time.sleep(.18)
                result.update(priced=list(values),picks=select(values,asof))
            else:
                if stage in ('0','1'):
                    dep=('a'if stage=='0'else'b')
                    earlier=HERE/(dep+'.json')
                    ok(earlier.exists()and clean(get(earlier))['done']<t0)
                    res,_=fetch('exchangeInfo',dict(symbols=symbols,showPermissionSets='false'))
                    ruleset=unique_rows(res['symbols'])
                    mm={}
                    for sym,v in ruleset.items():
                        try:mm[sym]=min_order(v)
                        except (KeyError,TypeError,ValueError):result['notes'][sym]='unknown minimum'
                    result['min']=mm
                rows,received=fetch('ticker/24hr',dict(type='FULL',symbols=symbols))
                out={}
                for sym,q in unique_rows(rows).items():
                    try:out[sym]=parse_quote(q,received)
                    except (KeyError,ValueError,TypeError):result['notes'][sym]='stale or invalid'
                result.update(receipt=received,ticks=out)
    except Halt as err:result.update(halt=True,reason=str(err))
    except Exception as err:result.update(halt=True,reason=type(err).__name__)
    result.update(done=time.time())
    if result['done']>=t1:result.update(halt=True,reason='late')
    digest=write(path,canon(result))
    print(stage,digest,'halt' if result['halt']else'ok',result.get('reason',''),len(result['attempts']),len(result.get('ticks',result.get('priced',[]))),len(result['notes']))
    if 'picks'in result:print(result['picks'])
if __name__=='__main__':
    lock=HERE/'Design.json'
    if sys.argv[1:]==['freeze']:
        ok(not lock.exists()and time.time()<START+2900 and not any(HERE.glob('began-*.json')))
        print(write(lock,canon(dict(terms=spec(),frozen=time.time()))))
    else:
        key,pin=sys.argv[1:]
        doc=get(lock);ok(sha(doc)==pin and canon(clean(doc)['terms'])==canon(spec()))
        ok(key in OFFSETS)
        request(key,pin)
