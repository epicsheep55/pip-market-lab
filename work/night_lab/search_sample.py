"""Compare two list widths on one public Raydium and one DEX response per manual check."""
import json
import os
import sys
import time
import hashlib
from pathlib import Path
from email.utils import parsedate_to_datetime

ROOT=Path(__file__).resolve().parent
CODE=ROOT.parent/'pip-night-candidate'
STORE=ROOT/'study'/'direct-search.json'
sys.path[:0]=[str(ROOT),str(CODE)]
import httpx
from data.direct_pools import pool_groups,URL,USDC
from data.feeds import _quote,_active_pool,_directional
from public_prices import unique,need,DEX


def public(client,url,ttl):
    with client.stream('GET',url) as r:
        need(r.status_code==200 and r.headers.get('content-encoding','identity')=='identity')
        age=int(r.headers.get('age',0))
        stamp=parsedate_to_datetime(r.headers['date']).timestamp()-age
        need(0<=age<=ttl and -3<=time.time()-stamp<=ttl)
        b=bytearray()
        for chunk in r.iter_bytes(32768):
            b.extend(chunk)
            need(len(b)<2000000)
        return stamp,json.loads(b,object_pairs_hook=unique)


def summarize(leading,extra,payload,stamp,now):
    need(isinstance(payload,list) and 0<=now-stamp<=90)
    targets=dict(leading+extra)
    need(0<len(targets)<=30 and len(targets)==len(leading)+len(extra))
    by_token={}
    for raw in payload:
        c=_quote(raw,stamp) if isinstance(raw,dict) else None
        if not c or c.mint not in targets:continue
        old=by_token.get(c.mint)
        if old is None or (old.liquidity_usd or 0)<(c.liquidity_usd or 0):by_token[c.mint]=c
    def group(ids):
        matched=[c for m,k in ids if (c:=by_token.get(m)) and c.pair==k and c.dex_id=='raydium'
                 and c.quote_mint==USDC and c.liquidity_usd and c.liquidity_usd>=25000]
        active=[c for c in matched if _active_pool(c,now)]
        code=lambda m:hashlib.sha256(m.encode()).hexdigest()[:18]
        return dict(ids=len(ids),matched=len(matched),active=[code(c.mint) for c in active],
                    directional=[code(c.mint) for c in active if _directional(c,now)])
    return dict(at=now,stamp=stamp,primary=group(leading),extra=group(extra))


def run():
    need(STORE.resolve()==STORE and STORE.parent.is_dir() and CODE.resolve()==CODE)
    db=json.loads(STORE.read_text('utf8')) if STORE.is_file() else []
    if db and time.time()-db[-1]['at']<300:
        print('One check permitted per five minutes.')
        return
    with httpx.Client(timeout=6,trust_env=False,follow_redirects=False,
                      headers={'Accept-Encoding':'identity'}) as client:
        at,p=public(client,URL,300)
        lead,extras=pool_groups(p)
        need(0<len(lead)+len(extras)<=30)
        stamp,payload=public(client,DEX+','.join(m for m,_ in lead+extras),90)
        need(time.time()-at<=300)
        row=summarize(lead,extras,payload,stamp,time.time())
    db.append(row)
    tmp=STORE.with_name(f'.direct-{os.getpid()}.tmp')
    with tmp.open('x',encoding='utf8') as f:json.dump(db,f,allow_nan=False)
    os.replace(tmp,STORE)
    print('Matched, active and buy-side · primary and additional',len(db),
        [(q['matched'],len(q['active']),len(q['directional'])) for q in (row['primary'],row['extra'])])


if __name__=='__main__':run()
