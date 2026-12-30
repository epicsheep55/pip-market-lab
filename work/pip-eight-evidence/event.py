"""A one-time public market observation, run manually within each predeclared window."""
from pathlib import Path
import time,math,httpx,json,sys
import native as n,indicative as q
from native import ok,S,H,D,ROOT,read,write
START=n.stamp('2026-12-25T18:00')
WINDOWS=[START+6*j*H for j in range(4)]
BASE=n.stamp('2026-12-25T00:00')
RAW=700000
CAP=50_000
def material():
    return n.hashes(['Quotes.md','indicative.py','event.py','replay-frozen.json','Followup.md'])
def guard():
    s=read('event-freeze.json')
    ok(s['files']==material()and s['created']<WINDOWS[0],'window definitions changed')
def marks(at,net):
    latest=at*1000-1
    with net.stream('GET','https://api.binance.com/api/v3/klines',params={'symbol':'SOLUSDC',
            'interval':'5m','startTime':BASE*1000,'endTime':latest,'limit':1000})as r:
        r.raise_for_status()
        data=bytearray()
        for chunk in r.iter_bytes(16384):
            data.extend(chunk)
            ok(len(data)<500000,'large price history')
        items=json.loads(data)
    values={}
    for row in items:
        ok(len(row)==12 and type(row[0])is int and row[0]%300000==0 and row[6]==row[0]+299999,'tick')
        t=row[0]//1000
        a,h,l,c,usd=[float(row[i])for i in (1,2,3,4,7)]
        ok(t not in values and BASE<=t and t+S<=at<time.time()and 0<l<=min(a,c)<=max(a,c)<=h
            and all(math.isfinite(x)and x>0 for x in (a,h,l,c,usd))and row[8]>0,'price data')
        values[t]=(a,h,l,c,usd)
    ok(len(values)==(at-BASE)//S,'incomplete 5-minute data')
    return sorted(values.items())
def opening(quote,check,rate):
    ok(check['raw']==quote['minimum']and quote['raw']==RAW,'not a matched quote')
    if max(quote['impact_pct'],check['impact_pct'])>1:return 'impact cap'
    unit=rate/1e9
    if .70+804475*unit>.8 or 10**7-804475<1150000:return 'setup or gas'
    if check['minimum']/1e6-2*CAP*unit<.70*.95:return 'return amount'
    if min(quote['minimum']*unit,check['minimum']/1e6,.7*.97)-CAP*unit<=.85*(.70+CAP*unit):return 'stop'
    return 'paired'
def wait_idle(end,required):
    while time.time()+required<=end:
        if q.quiet(required):return True
        if (q.STATE/'STOP').exists() or not(q.STATE/'DISARM').exists():return False
        time.sleep(1.2)
    return False
def run(j):
    guard()
    ok(0<=j<4,'index')
    at=WINDOWS[j]
    end=at+900
    dest='event-'+str(j)+'.json'
    ok(at+S<=time.time()<end and not (ROOT/dest).exists(),'outside window, or point taken')
    event=dict(at=at,observed=time.time(),buy=None,reverse=None,close=None,reason='no opening',sale='no earlier pair')
    with httpx.Client(timeout=4.5,trust_env=False,follow_redirects=False,headers={'Cache-Control':'no-cache'})as c:
        try:
            event['bars']=marks(at+S,c)
            rate=event['bars'][-2][1][3]
            event['sol']=rate
            prev='event-'+str(j-1)+'.json'
            if j and (ROOT/prev).exists():
                prior=read(prev)
                ok(prior['at']==at-6*H,'wrong prior')
                if prior['reason']=='paired':
                    event['sale']='no quiet interval'
                    if wait_idle(end,8):
                        x=q.get(c,q.SOL,q.USDC,prior['buy']['minimum'])
                        event['close']=x
                        event['sale']='observed'if x['impact_pct']<=1 and x['received']<=end else 'impact or time'
                        time.sleep(2.7)
            if j<3 and wait_idle(end,14):
                a=q.get(c,q.USDC,q.SOL,RAW)
                event['buy']=a
                time.sleep(2.6)
                event['reason']='return unavailable'
                if q.quiet(7)and time.time()+5<=end:
                    b=q.get(c,q.SOL,q.USDC,a['minimum'])
                    event['reverse']=b
                    event['reason']=opening(a,b,rate)if b['received']<=end and b['received']-a['at']<=12 else 'expired'
        except httpx.HTTPStatusError as e:
            event['error']='provider '+str(e.response.status_code)
        except (httpx.HTTPError,AssertionError,ValueError,KeyError,TypeError,ArithmeticError,OSError)as e:
            event['error']=type(e).__name__
    event['saved']=time.time()
    dg=write(dest,event)
    print('point',j,dg,event['reason'],event['sale'],event.get('error',''),len(event.get('bars',[])))
def check_tick(z,at,want=None):
    ok(z and at+S<=z['at']<=z['received']<=at+900 and z['received']-z['at']<=10,'quote window')
    ok((want is None or z['raw']==want)and 0<=z['impact_pct']<=1 and 0<=z['bps']<=75 and
        abs(z['amount']*(10000-z['bps'])-z['minimum']*10000)<=10000 and 0<z['minimum']<=z['amount'],'quote amounts')
def summarize():
    guard()
    collected=[]
    hist={}
    for j,t in enumerate(WINDOWS):
        name='event-'+str(j)+'.json'
        if not(ROOT/name).is_file():
            collected.append(None);continue
        packet=read(name)
        ok(packet['at']==t,'wrong market window')
        collected.append(packet)
        if 'bars'in packet:
            for sec,b in packet['bars']:
                ok(sec+S<=t+S and sec>=BASE,'quote label')
                if sec not in hist:hist[sec]=b
    if not hist:return []
    # Retain first observation for each time period.
    from tail import load_tail
    hist.update(load_tail())
    hist.update(n.spool('SOLUSDC','2026-11'))
    out=[]
    for j,x in enumerate(collected[:-1]):
        if x is None:
            out.append(dict(t=WINDOWS[j],status='closed without reading'if time.time()>=WINDOWS[j]+900 else 'awaiting reading'))
            continue
        t=WINDOWS[j];v=collected[j+1]
        z=dict(t=t,status=x['reason'],signals=list(n.flags(hist,t))if all(k in hist for k in range(t-30*D-S,t,S))else None)
        out.append(z)
        if 'error'in x:z['error']=x['error']
        if x['reason']!='paired':continue
        a=x['buy'];b=x['reverse']
        check_tick(a,t,RAW);check_tick(b,t,a['minimum'])
        ok(opening(a,b,x['sol'])=='paired'and b['at']-a['received']>=2.5 and b['received']-a['at']<=12,'invalid pair')
        z.update(immediate=b['minimum']/1e6,minimum=a['minimum'],entry=x['sol'])
        if not v or v['sale']!='observed':
            z['status']=('awaiting next quote'if time.time()<t+6*H+900 else 'resale unavailable')
            continue
        sale=v['close'];check_tick(sale,t+6*H,a['minimum'])
        fee=(x['sol']+v['sol'])/1e9
        z.update(status='quoted',exit=v['sol'],returned=sale['minimum']/1e6,
            minutes=(sale['at']-a['at'])/60,fees=fee*CAP,
            net=(sale['minimum']-RAW)/1e6-fee*CAP,lower=(sale['minimum']-RAW)/1e6-fee*21000,
            stress=(sale['minimum']*99//100-RAW)/1e6-fee*CAP)
        if z['signals']is not None and all(k in hist for k in range(t+S,t+6*H+S,S)):
            price=hist[t+S][0]
            touched=next((hist[k][2]for k in range(t+S,t+6*H+S,S) if hist[k][2]<=.88*price),None)
            z['short_change']=(touched or hist[t+6*H][3])/price-1
    return out
if __name__=='__main__':
    if sys.argv[1]=='seal':
        ok(time.time()<START,'late')
        print(write('event-freeze.json',dict(created=time.time(),files=material())))
    elif sys.argv[1]=='report':print(summarize())
    else:run(int(sys.argv[1]))