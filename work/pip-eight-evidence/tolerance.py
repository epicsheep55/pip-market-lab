"""Single manual public price check. Only native SOL and USDC. No signer or wallet API."""
from __future__ import annotations
import sys,json,math,time
from email.utils import parsedate_to_datetime
import httpx
import indicative as market
import native as n
from native import ROOT,ok,read,write,stamp
CLOCK=tuple(stamp(x)for x in ('2026-12-25T16:15','2026-12-26T00:25','2026-12-26T06:25','2026-12-26T12:45'))
ORDER=((75,15),(15,75),(15,75),(75,15))
RAW=700000
FEE=6129
ENDPOINT='https://api.jup.ag/swap/v2/order'
LOCK='tolerance-freeze.json'
FILES=['Tolerance.md','tolerance.py','test_tolerance.py','indicative.py']
def freeze():
    ok(time.time()<CLOCK[0]and not(ROOT/LOCK).exists(),'window')
    print(write(LOCK,dict(at=time.time(),files=n.hashes(FILES))))
def guard():
    plan=read(LOCK)
    ok(plan['at']<CLOCK[0]and n.hashes(FILES)==plan['files'],'study changed')
def safe(z,first,last,qty,bps):
    ok((first,last)in ((market.SOL,market.USDC),(market.USDC,market.SOL)) and first!=last and type(qty)is int and 0<qty<2*10**9 and type(bps)is int and bps in (15,75),'pair')
    ok(type(z)is dict and z.get('transaction')is None and z.get('taker')is None and not z.get('errorCode'),'price only')
    ok(z['inputMint']==first and z['outputMint']==last and z['inAmount']==str(qty)
       and type(z['slippageBps'])is int and z['slippageBps']==bps and z.get('swapMode','ExactIn')=='ExactIn','mismatch')
    ok(all(type(z[k])is str and z[k].isdigit() and z[k].isascii() and 0<len(z[k])<=12 for k in ('outAmount','otherAmountThreshold')),'integer outputs')
    received,minimum=int(z['outAmount']),int(z['otherAmountThreshold'])
    ok(0<minimum<=received and abs(received*(10000-bps)-minimum*10000)<=10000,'minimum')
    y=z.get('priceImpact')
    ok(y is not None and type(y)in (str,int,float),'impact field')
    impact=abs(float(y))
    ok(math.isfinite(impact)and impact<=1,'impact')
    return dict(raw=qty,amount=received,minimum=minimum,impact=impact,bps=bps)
def quiet(secs):
    return bool(not(market.STATE/'STOP').exists()and market.quiet(secs))
def fetch(net,into,amount,bps,end,minimum):
    ok(type(into)is bool and type(amount)is int and bps in (15,75),'mode')
    ok((into and amount==RAW)or(not into and 0<amount<2*10**9),'quantity')
    a,b=(market.USDC,market.SOL)if into else (market.SOL,market.USDC)
    ok(quiet(minimum) and time.time()+minimum<end,'no time for request')
    start=time.time()
    with net.stream('GET',ENDPOINT,params=dict(inputMint=a,outputMint=b,amount=str(amount),slippageBps=str(bps)))as resp:
        resp.raise_for_status()
        data=bytearray()
        for part in resp.iter_bytes(16384):
            data.extend(part);ok(len(data)<=100000,'response length')
        received=time.time()
        ok(start<=received<end and received-start<=4.6 and -4<=received-parsedate_to_datetime(resp.headers['date']).timestamp()<=8,'stale response')
        v=safe(json.loads(data),a,b,amount,bps)
    return dict(**v,at=start,received=received)
def point(net,bps,end):
    while time.time()+18<end and not quiet(17):
        ok((market.STATE/'DISARM').exists()and not(market.STATE/'STOP').exists(),'session changed')
        time.sleep(.9)
    a=fetch(net,True,RAW,bps,end,16)
    time.sleep(2.8)
    b=fetch(net,False,a['minimum'],bps,end,10)
    time.sleep(2.8)
    c=fetch(net,False,a['amount'],bps,end,5)
    return dict(bps=bps,buy=a,floor=b,expected=c)
def analyze(z,bps,lo,hi):
    a,b,c=z['buy'],z['floor'],z['expected']
    ok(z['bps']==bps and a['raw']==RAW and b['raw']==a['minimum']and c['raw']==a['amount'],'wrong reverse quantity')
    for t in (a,b,c):
        ok(t['bps']==bps and lo<=t['at']<=t['received']<hi and t['received']-t['at']<=4.6,'schedule')
        ok(0<=t['impact']<=1 and all(type(t[k])is int for k in ('raw','minimum','amount'))and
           0<t['minimum']<=t['amount'] and abs(t['amount']*(10000-bps)-t['minimum']*10000)<=10000,'invalid quote')
    ok(b['at']-a['received']>=2.7 and c['at']-b['received']>=2.7 and c['received']-a['at']<=16,'time limit')
    def result(v):
        return dict(receipt=v/n.U,net=(v-RAW-FEE)/n.U,needed=(RAW+FEE)/v-1)
    return dict(bps=bps,start=a['at'],duration=c['received']-a['at'],first=a['amount'],low=a['minimum'],
                expected=result(c['amount']),worst=result(b['minimum']),gap=(c['amount']-b['minimum'])/n.U)
def summary(data,j):
    lo=CLOCK[j];hi=lo+600
    ok(data['i']==j and lo<=data['at']<hi and len(data['trials'])<=2,'window')
    out=[analyze(z,b,lo,hi)for z,b in zip(data['trials'],ORDER[j])]
    if len(out)==2:
        a,b=out
        ok(b['start']-a['start']-a['duration']>=2.7 and b['start']+b['duration']-a['start']<=180,'too far apart')
    return dict(t=lo,complete=len(out)==2 and not data.get('error'),error=data.get('error'),rows=out)
def file(j):return 'tolerance-'+str(j)+'.json'
def run(j):
    guard()
    ok(0<=j<4 and not(ROOT/file(j)).exists() and CLOCK[j]<=time.time()<CLOCK[j]+600,'window unavailable')
    for i in range(j):
        if (ROOT/file(i)).exists():ok(read(file(i)).get('error')!='provider 429','rate limited')
    data=dict(i=j,at=time.time(),trials=[])
    try:
        with httpx.Client(trust_env=False,follow_redirects=False,timeout=4.0,headers={'Cache-Control':'no-cache'})as net:
            end=CLOCK[j]+600
            for bps in ORDER[j]:
                if data['trials']:
                    time.sleep(2.8)
                    end=min(end,data['trials'][0]['buy']['at']+180)
                p=point(net,bps,end)
                analyze(p,bps,CLOCK[j],end)
                data['trials'].append(p)
            ok(summary(data,j)['complete'],'incomplete')
    except httpx.HTTPStatusError as e:data['error']='provider '+str(e.response.status_code)
    except (httpx.HTTPError,OSError,KeyError,ValueError,ArithmeticError,TypeError,OverflowError)as e:
        data['error']=str(e)if type(e)is ValueError and str(e)in ('session changed','no time for request','time limit','mismatch','minimum','impact','impact field','price only','stale response','too far apart')else type(e).__name__
    data['finished']=time.time()
    print(write(file(j),data),summary(data,j))
def current():
    guard();out=[]
    for j,t in enumerate(CLOCK):
        if (ROOT/file(j)).is_file():out.append(summary(read(file(j)),j))
        else:out.append(dict(t=t,complete=False,error='No reading'if time.time()>=t+600 else'Awaiting reading',rows=[]))
    return out
if __name__=='__main__':
    if sys.argv[1]=='freeze':freeze()
    elif sys.argv[1]=='status':print(current())
    else:run(int(sys.argv[1]))

