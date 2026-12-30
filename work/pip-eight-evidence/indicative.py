"""One bounded observation of unsigned public SOL/USDC prices. No address, key or trade."""
from pathlib import Path
import re,time,sys,json,math,httpx
from decimal import Decimal as D
from email.utils import parsedate_to_datetime
ROOT=Path(__file__).resolve().parent
STATE=ROOT.parents[1]/'outputs/crypto_consensus/runtime/mainnet'
USDC='EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v'
SOL='So11111111111111111111111111111111111111112'
def quiet(n):
    try:
        now=time.time()
        s=json.loads((STATE/'status.json').read_bytes())
        p=s['portfolio']
        return (s['phase']=='watching' and not s.get('fault_streak') and len(s['workers'])==12
           and s['scans'] and 4<now-s['at']<27 and s['next_scan_at']>now+n and (STATE/'DISARM').exists()
           and p['positions']==[] and not p.get('authorized',True) and not p.get('pending',True)
           and all(not x['approved'] and not x['entered'] for x in s['scans'])
           and not (STATE/'STOP').exists())
    except (OSError,ValueError,KeyError,TypeError):return False
def get(net,first,second,qty):
    start=time.time()
    r=net.get('https://api.jup.ag/swap/v2/order',params=dict(inputMint=first,outputMint=second,amount=str(qty),slippageBps='75'))
    r.raise_for_status()
    now=time.time()
    assert len(r.content)<100000 and -4<=now-parsedate_to_datetime(r.headers['date']).timestamp()<=8
    z=r.json()
    assert not z.get('transaction') and not z.get('taker') and not z.get('errorCode')
    assert (z['inputMint'],z['outputMint'],z['inAmount'])==(first,second,str(qty))
    out=int(z['outAmount']);low=int(z['otherAmountThreshold']);slip=z['slippageBps']
    assert out>=low>0 and 0<=slip<=75 and abs(out*(10000-slip)-low*10000)<=10000
    impact=abs(float(z['priceImpact']))if 'priceImpact'in z else abs(float(z['priceImpactPct'])*100)
    assert math.isfinite(impact)
    return dict(at=start,received=now,raw=qty,amount=out,minimum=low,impact_pct=impact,bps=slip)
def check(label):
    assert re.fullmatch('sample[0-9]',label)
    p=ROOT/(label+'.json')
    assert not p.exists()
    stop=time.monotonic()+230
    while not quiet(14):
        if time.monotonic()>stop:return 'No quote, no opening'
        time.sleep(1.3)
    with httpx.Client(timeout=4.5,trust_env=False,follow_redirects=False,headers={'Cache-Control':'no-cache'})as c:
        a=get(c,USDC,SOL,750000)
        time.sleep(2.5)
        if not quiet(7):return 'Second quote deferred'
        b=get(c,SOL,USDC,a['minimum'])
    assert b['received']-a['at']<12
    data=dict(buy=a,reverse=b,minimum_roundtrip=b['minimum']/a['raw'],signed=False)
    with p.open('x')as f:json.dump(data,f,sort_keys=True,allow_nan=False)
    return data
if __name__=='__main__':
    try:print(check(sys.argv[1]))
    except httpx.HTTPStatusError as e:print('provider',e.response.status_code)
    except httpx.HTTPError as e:print(type(e).__name__)
