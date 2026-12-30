"""Bounded, public, price-only queue comparison. It has no wallet interface.

Once per sampled scan, test whether a fresher overlooked pool looked stronger than
the most recently repeated lead. Only compare pairs observed together. Independently
record the narrow rotation rule when it would change an existing research slot.
A shift in price is never an order or an execution claim.
"""
import asyncio
import json
import time
import hashlib
from email.utils import parsedate_to_datetime
from dataclasses import replace
from pathlib import Path
from datetime import datetime,timezone
import sys

HOME=Path(__file__).resolve().parent
MODELS=HOME.parent/'pip-night-candidate'
sys.path[:0]=[str(HOME),str(MODELS)]
from data.feeds import _quote, _active_pool, _entry_hint, _directional, _flow_lead, rotate_weak_lead
from data.volume_history import _checkpoint
from data.review_memory import remember, measured_surge, directional_counts
from core.models import Candidate
from core.storage import read, write, fingerprint
from core.voting_engine import tally
from agents.market import entry_signal, ENTRY_READY
import httpx
from public_prices import market_ok, mint_address, instrument, identity, unique, need, DEX

STATE=HOME.parents[1]/'outputs'/'crypto_consensus'/'runtime'/'mainnet'
OUTPUT=HOME/'study'/'comparison.json'
UNTIL=datetime(2026,12,24,7,tzinfo=timezone.utc).timestamp()
HORIZONS=(300,900)
CADENCE=65
NOT_AFTER=UNTIL-max(HORIZONS)-60

def code(s):return hashlib.sha256(s.encode('utf8')).hexdigest()[:18]

def context(s, now):
    """Only evidence from earlier live reviews may steer the replay."""
    recent={}
    history={}
    cycle=s['cycle']
    logs=[]
    for f in [STATE/'decisions.jsonl',STATE/'decisions.1.jsonl']:
        if not f.is_file():continue
        with f.open('rb') as stream:
            stream.seek(0,2)
            start=max(0,stream.tell()-990000)
            stream.seek(start)
            if start:stream.readline()
            logs=stream.readlines()+logs
        if start:break
    current=[]
    for line in logs:
        try:
            r=json.loads(line)
            if (r['source']!='live' or r.get('reference_only') is not False or r['cycle']>cycle
                    or r.get('faults') or not 0<=now-r['at']<=600):continue
            if r['evidence']['mint']!=r['mint'] or r['evidence_hash']!=fingerprint(r['evidence']):continue
            check=tally(r['votes'])
            if check.faults or check.yes!=r['yes'] or list(check.vetoes)!=r['vetoes'] or check.approved!=r['approved']:continue
            if r['cycle']==cycle:
                current.append(Candidate(**r['evidence']))
            else:
                recent[r['mint']]=r['cycle']
                remember(history,r,now)
        except (ArithmeticError,ValueError,TypeError,KeyError,AttributeError):continue
    if set(c.mint for c in current)!={r['mint'] for r in s.get('scans',())}:current=[]
    return current,recent,history

def universe(w,current,snapshot,now):
    """Single 30-ID cap. Active pairs from the public rolling-volume cache only."""
    amounts={}
    for (m,p),series in w._pools.items():
        if not series:continue
        t,v=series[-1]
        if v is None or not 0<=now-t<=90 or v<1000:continue
        amounts[m]=max(v,amounts.get(m,0))
    first=[c.mint for c in current if mint_address(c.mint)]
    later=[m for m in sorted(amounts,key=lambda m:(-amounts[m],m)) if mint_address(m)]
    # Never let a research follow-up crowd out the actual candidates.
    wanted=list(dict.fromkeys(first+list(snapshot)+later))[:30]
    return wanted

async def quotes(client,ids):
    need(0<len(ids)<=30 and all(mint_address(x) for x in ids))
    async with client.stream('GET',DEX+','.join(ids),headers={'Accept-Encoding':'identity','Cache-Control':'no-cache'},
                             follow_redirects=False,timeout=6) as response:
        if response.status_code in (403,418,429,451):
            raise PermissionError('pause')
        need(response.status_code==200 and response.headers.get('content-encoding','identity')=='identity')
        age=int(response.headers.get('age',0))
        stamp=parsedate_to_datetime(response.headers['date']).timestamp()-age
        need(0<=age<=30 and -2<=time.time()-stamp<=30)
        b=bytearray()
        async for part in response.aiter_bytes(32768):
            b.extend(part)
            need(len(b)<=2200000)
        payload=json.loads(b,object_pairs_hook=unique)
    need(isinstance(payload,list) and time.time()-stamp<=30)
    pairs={}
    for r in payload:
        c=_quote(r,stamp) if isinstance(r,dict) else None
        if c and c.mint in ids and market_ok(instrument(c)):
            k=identity(instrument(c))
            pairs[k]=c if k not in pairs or pairs[k]==c else None
    return {k:c for k,c in pairs.items() if c}

def eligible(q,c):
    return (q.mint,q.pair,q.dex_id,q.quote_mint)==(c.mint,c.pair,c.dex_id,c.quote_mint)

def pool_for(w,pairs,current,now):
    seen={}
    existing={c.mint:c for c in current}
    for i,c in pairs.items():
        if not _active_pool(c,now) or (c.mint,c.pair) not in w._pools:continue
        if c.mint in existing and not eligible(c,existing[c.mint]):continue
        if c.mint not in seen or seen[c.mint].liquidity_usd<c.liquidity_usd:
            seen[c.mint]=c
    return [replace(c,**w.observe(c,now)) for c in seen.values()]

def point(c):
    return dict(instrument=instrument(c),token=code(c.mint),at=c.observed_at,price=c.price,
                change_5m=c.change_5m,depth=c.liquidity_usd,activity=c.volume_5m,
                directional=directional_counts(c),surge=measured_surge(c))

def choices(pool,current,recent,history,cycle,now,recorded):
    """Return cross-check and narrowly supported rotations. Zero commentary enters the scorer."""
    held={c.mint for c in current}
    poolby={c.mint:c for c in pool}
    actual=[poolby[c.mint] for c in current if c.mint in poolby]
    if not actual:return []
    out=[]
    updated=rotate_weak_lead(actual,pool,history,recent,(),cycle,now)
    for old,new in zip(actual,updated):
        if old.mint!=new.mint:
            out.append(('narrow',old,new))
    # Stand-alone exploratory comparison, fixed before looking at future returns.
    # Only the first occurrence of either token in this cohort is eligible.
    baseline=[c for c in actual if not directional_counts(c) and not measured_surge(c)
              and c.mint in recent and cycle-recent[c.mint]<=4 and code(c.mint) not in recorded]
    alternatives=[c for c in pool if c.mint not in held and code(c.mint) not in recorded
                  and cycle-recent.get(c.mint,-10)>=2 and _entry_hint(c,now) and _directional(c,now)
                  and not ((c.mint,c.pair) in history and history[(c.mint,c.pair)].penalty(c,now))]
    if baseline and alternatives:
        old=max(baseline,key=lambda c:(recent[c.mint],c.volume_5m,c.mint))
        new=max(alternatives,key=lambda c:(_flow_lead(c,now),c.liquidity_usd>=100000,c.volume_5m,c.mint))
        out.append(('explore',old,new))
    return out

def pending(rows,now):
    return [(pair,h) for pair in rows for h in HORIZONS if str(h) not in pair['marks']
            and h<=now-pair['at']<h+60]

def finish_marks(rows,pairs,now):
    for pair,h in pending(rows,now):
        changes=[]
        for key in ('old','new'):
            c=pairs.get(identity(pair[key]['instrument']))
            if not c or not (pair['at']+h<=c.observed_at<=now and now-c.observed_at<=30):break
            changes.append(round(100*(c.price/pair[key]['price']-1),6))
        if len(changes)==2:
            pair['marks'][str(h)]=dict(old=changes[0],new=changes[1],received=now)

def record(data,choices,now,cycle):
    for kind,old,new in choices:
        # No substitution after seeing which quote survived.
        if now>NOT_AFTER:return
        data['pairs'].append(dict(at=now,cycle=cycle,kind=kind,old=point(old),new=point(new),marks={}))
        if kind=='explore':
            data['used'].extend([code(old.mint),code(new.mint)])

async def run():
    need(HOME.name=='night_lab' and OUTPUT.resolve()==OUTPUT and OUTPUT.parent.is_dir() and MODELS.resolve()==MODELS)
    forbidden={'live.session','live.vault','live.orders','live.exchange','live.book','live.recovery'}
    need(not (set(sys.modules)&forbidden))
    if OUTPUT.exists():
        data=read(OUTPUT)
        need(data['schema']==1 and not data.get('finished'))
    else:
        data=dict(schema=1,start=time.time(),calls=0,cycles=0,rows=0,full=0,skips=0,eligible=0,
                  failures={},pairs=[],used=[],last=0,cycle=0,next_check=0,next_sample=0,pause=0)
    print("Paired public market comparison started. No order access.",flush=True)
    async with httpx.AsyncClient(trust_env=False,timeout=7,follow_redirects=False) as client:
        while time.time()<UNTIL and not (HOME/'end-study').exists():
            now=time.time()
            if now<max(data['pause'],data['next_check']):
                await asyncio.sleep(3)
                continue
            s=read(STATE/'status.json')
            sample=(now<=NOT_AFTER and now>=data['next_sample'] and s.get('phase')=='watching'
                    and s.get('cycle',0)>data['cycle'] and s.get('scans')
                    and 0<=now-s.get('at',0)<=19 and s.get('portfolio',{}).get('armed') is True)
            due=pending(data['pairs'],now)
            if not sample and not due:
                if now>NOT_AFTER and not any(now-q['at']<960 and '900' not in q['marks'] for q in data['pairs']):break
                await asyncio.sleep(3)
                continue
            current=[]; history={}; recent={}
            try:
                if sample:
                    data['cycle']=s['cycle']
                    data['next_sample']=time.time()+CADENCE
                    current,recent,history=context(s,now)
                follow=[p[side]['instrument']['mint'] for p,h in due for side in ('old','new')]
                if not current and not follow:
                    data['skips']+=1
                    await asyncio.sleep(2)
                    continue
                if current:
                    cache=_checkpoint(STATE/'dex-volume-v1.json',now)
                    ids=universe(cache,current,follow,now)
                else:
                    ids=list(dict.fromkeys(follow))[:30]
                data['calls']+=1
                data['next_check']=time.time()+21
                async with asyncio.timeout(8): prices=await quotes(client,ids)
                observed=time.time()
                if observed>UNTIL:break
                finish_marks(data['pairs'],prices,observed)
                if current:
                    pool=pool_for(cache,prices,current,observed)
                    data['cycles']+=1
                    data['rows']+=len(pool)
                    data['full']+=int(all(c.mint in {p.mint for p in pool} for c in current))
                    fits=choices(pool,current,recent,history,s['cycle'],observed,set(data['used']))
                    data['eligible']+=int(bool(fits))
                    record(data,fits,observed,s['cycle'])
            except Exception as exc:
                key=type(exc).__name__
                data['failures'][key]=data['failures'].get(key,0)+1
                data['pause']=time.time()+(900 if isinstance(exc,PermissionError) else 60)
            data['last']=time.time()
            write(OUTPUT,data)
            await asyncio.sleep(3)
    data['last']=time.time()
    data['finished']=True
    write(OUTPUT,data)
    print('Paired comparison closed',data['cycles'],len(data['pairs']),data['calls'])

if __name__=='__main__':asyncio.run(run())
