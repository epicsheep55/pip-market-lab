"""One separate public quote for the next same-scan split diagnostic. Never a taker."""
from pathlib import Path
import asyncio, sys, time, json, hashlib, httpx
from types import SimpleNamespace
here=Path(__file__).resolve().parent
app=here.parents[4]/'outputs/crypto_consensus'
sys.path.insert(0,str(app))
state=app/'runtime/mainnet'
from core.storage import read, fingerprint, locked
from data import entry_quotes as q
from data.market_checks import mint_address
from live.tokens import USDC,WSOL
started=here/'Started.json'
result=here/'Observed.json'

def snapshot():
    s=read(state/'status.json')
    p=s['portfolio']
    if (s.get('mode')!='live' or s.get('paper') is not False or not (state/'DISARM').is_file()
        or (state/'STOP').exists() or any(p.get(x)is not False for x in ('authorized','connected','armed','pending'))
        or p.get('positions')!=[] or any(locked(state/(n+'.lock')) for n in ('execution','active'))):
        raise RuntimeError("not watch-only")
    return s

def ready(s):
    now=time.time()
    return (s['cycle']>17749 and s['phase']=='watching' and 3<=now-s['at']<=18
            and 9<=s['next_scan_at']-now<=30 and all(r.get("approved")is False and r.get('reference_only')is True
            and not any(k in r.get("quote_status","") for k in ("rate limited","cooldown","HTTP 429")) for r in s['scans']))

def select(s):
    if not ready(s):return
    sig=read(state/'signals.json')
    if sig.get('cycle')!=s['cycle'] or sig.get('run_id')!=s['run_id']:return
    for r,c in zip(s['scans'],sig['candidates'],strict=True):
        if (r.get("quote_status")!="entry unsupported route split" or r.get("source")!="live"
            or c.get('source')!='live' or r.get('evidence_hash')!=fingerprint(c) or c.get('mint')!=r.get('mint')
            or not all(mint_address(c[k]) for k in ('mint','pair')) or len({c['mint'],c['pair'],USDC,WSOL})!=4
            or c.get('dex_id')!='pumpswap' or c.get('quote_mint') not in (WSOL,USDC) or r.get('amount') not in (.50,.82)
            or not all(isinstance(c.get(k),(int,float)) and 0<=time.time()-c[k]<=90 for k in ('observed_at','migration_at'))
            or not all(any(v['agent']==key and v['vote']=='YES' for v in r['votes']) for key in ('RUG_GUARD','MIGRATION'))):continue
        return SimpleNamespace(**{k:c[k]for k in ('mint','pair','dex_id','quote_mint')}),round(r['amount']*1000000)

def describe(d,c):
    out=[]
    for e in d.get("routePlan",[])[:6]:
        i=e['swapInfo']
        b=e.get("bps")
        a=e.get("candidateSwaps")
        edge=(i.get('inputMint'),i.get('outputMint'))
        out.append(dict(bridge=edge==(USDC,WSOL),pool=edge==(c.quote_mint,c.mint),
               starts_path=edge==(USDC,WSOL if c.quote_mint==WSOL else c.mint),
               bps_ok=type(b)is int and 0<b<=10000,alts=0 if a is None else len(a) if type(a)is list else -1,
               matches_pool=i.get('ammKey')==c.pair))
    return out

def save(p,x):
    with p.open("x",encoding="utf8")as f:json.dump(x,f,sort_keys=True,indent=2)

async def sample(s,c,raw):
    a=dict(cycle=s['cycle'],amount_raw=raw,via_wsol=c.quote_mint==WSOL,watch_only=True,public=True)
    original=q._request
    async def one(client,method,url,*,ttl,auth,params):
        t=snapshot()
        if (not ready(t) or t['cycle']!=s['cycle'] or t['at']!=s['at'] or started.exists() or result.exists()
            or (method,url,ttl,auth)!=('GET','https://api.jup.ag/swap/v2/order',8,None)
            or set(params)!={'inputMint','outputMint','amount','slippageBps','excludeRouters','excludeDexes'}
            or (params['inputMint'],params['outputMint'],params['amount'])!=(USDC,c.mint,str(raw))):
            raise RuntimeError("no request")
        a['dispatched']=time.time()
        save(started,a)
        d=await original(client,method,url,ttl=ttl,auth=auth,params=params)
        a['received']=time.time()
        if any(d.get(k)not in(None,"") for k in ("transaction","swapTransaction","swapInstruction","taker","receiver","payer")):
            raise RuntimeError("unexpected reply")
        a['steps']=describe(d,c)
        return d
    async with httpx.AsyncClient(trust_env=False,follow_redirects=False)as client:
        q._request=one
        try:
            await q._leg(client,q._Pace(),c,USDC,c.mint,raw,plan=None,deadline=time.monotonic()+5)
            a['status']='entry_only'
        except q.Unavailable as exc:
            a['status']=str(exc) if str(exc)in('unsupported route split','rate limited','stale response','HTTP 400') else 'other refusal'
        except Exception:
            a['status']='unclassified'
        finally:q._request=original
    if started.exists():
        a['same_cycle_after']=snapshot()['cycle']==s['cycle']
        save(result,a)
        print(json.dumps(a))
        return True
    return False

async def run():
    if started.exists() or result.exists():raise RuntimeError("already attempted")
    m=json.loads((here.parent/'trial02.json').read_bytes())
    for k in ('data/entry_quotes.py','data/market_checks.py'):
        if hashlib.sha256((app/k).read_bytes()).hexdigest()!=m[k]:raise RuntimeError("reader changed")
    end=time.monotonic()+205
    while time.monotonic()<end:
        s=snapshot()
        found=select(s)
        if found and await sample(s,*found):return
        await asyncio.sleep(1.4)
    print("No matching split during this interval. No request.")
if __name__=='__main__':asyncio.run(run())
