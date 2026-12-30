"""Fixed-window paper study. All state is private to this disposable lab, no order client."""
from __future__ import annotations
import asyncio
import collections
import hashlib
import json
import math
import os
import re
import sys
import time
from pathlib import Path
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent/'pip-signal-test-copy'
sys.path[:0] = [str(HERE), str(SOURCE)]
STATE = HERE.parents[1]/'outputs'/'crypto_consensus'/'runtime'/'mainnet'
RUN = HERE/'study'
CUTOFF = datetime(2026, 12, 24, 7, tzinfo=timezone.utc).timestamp()
HORIZONS = (300,900)
import httpx
import public_prices as pp
import revote
import simbook
from core.storage import write, read
from core.models import AGENTS, Candidate, Plan
from agents.proof import recent_sale, route_risk, volume_complete
from agents.trade import estimated_round_trip_ok
from core.limits import limits_for
from dataclasses import replace

def digest(s):
    return hashlib.sha256(s.encode('utf8')).hexdigest()[:18]

def existing_vote(x):
    return {v['agent'] for v in x.get('votes',[]) if v['vote']=='YES'}

def checked_paths():
    if (HERE.name!='night_lab' or SOURCE.resolve()!=SOURCE or RUN.resolve()!=RUN
        or STATE.resolve()!=STATE or RUN.is_relative_to(STATE) or STATE.is_relative_to(RUN)):
        raise RuntimeError('Separate directories required')
    manifest = read(HERE.parent/'pip-signal-manifest.json')
    if not manifest or any(hashlib.sha256((SOURCE/k).read_bytes()).hexdigest()!=v for k,v in manifest.items()):
        raise RuntimeError('Unexpected lab dependency')
    # The live package contributes only public token constants and mint validation.
    if any(k.startswith('live.') and k!='live.tokens' for k in sys.modules):
        raise RuntimeError('Unexpected wallet code in research process')
    RUN.mkdir(exist_ok=True)

def public_account(s, now, since):
    p=s.get('portfolio',{})
    if p.get('mode')!='live' or p.get('execution')!='real' or not isinstance(p.get('history'),list):
        return {}
    fresh = bool(p.get('connected') is True and pp.number(p.get('as_of'),now-30,now))
    events=[h for h in p['history'] if pp.number(h.get('at'),since,now)]
    receipts = {(e.get('signature'),e.get('slot')) for e in events}
    if len(receipts)!=len(events) or any(not (x and y) for x,y in receipts):
        return {}
    positions=p.get('positions',[])
    fields = ('as_of','realized','unrealized','cash','lamports','equity','usdc_price','sol_price',
              'external_debits_usd','external_usdc_raw','external_lamports')
    return dict(connected=fresh, armed=fresh and p.get('armed') is True,
                authorized=p.get('authorized') is True, pending=p.get('pending'),
                fills=len(receipts), buys=sum(e.get('action')=='BUY' for e in events),
                sells=sum(e.get('action') in (*simbook.STOPS, simbook.TP1,simbook.TP2) for e in events),
                fees=sum(e['fee_lamports'] for e in events if type(e.get('fee_lamports')) is int),
                positions=len(positions), stale=len(p.get('stale',[])),
                **{k:p.get(k) for k in fields if pp.number(p.get(k),-1e10,1e15)})

def rates_from_account(a, now):
    if (a.get('connected') and pp.number(a.get('as_of'),now-22,now)
            and pp.number(a.get('sol_price'),.01,1e5) and pp.number(a.get('usdc_price'),.995,1.005)):
        return dict(sol_usd=a['sol_price'], usdc_usd=a['usdc_price'], rates_at=a['as_of'])
    return {}

def compact(c, r, replay):
    """No chat, user identifiers, wallet address or social content in the research file."""
    votes=existing_vote(r)
    at=r['at']
    e=r['evidence']
    quote_gap=None
    if r.get('quote_coverage') and c.entry_quote_raw and c.return_quote_raw and c.quote_full:
        quote_gap=round(100*(1-c.return_quote_raw/c.entry_quote_raw),6)
    notes=next((n[15:] for n in c.notes if n.startswith('GeckoTerminal: ')),'')
    p,sep,b=notes.partition(' / Shrine: ')
    flow = ('429' if p=='HTTP 429' else 'cooldown' if p=='HTTP 429 cooldown' else 'budget'
            if p=='local request limit' else 'primary' if re.match(r'^\d+ swaps',p) else 'other')
    dev=(c.dev_status or '').lower()
    queue=re.search(r'(\d+)/(\d+)',dev)
    why=('complete' if r.get('dev_coverage') else 'limit999' if '999 signatures' in dev
         else 'limit600' if '600 successful' in dev else 'pending' if queue
         else 'unavailable' if ('unavailable' in dev or 'limited' in dev) else 'other')
    q=(c.quote_status or '').lower()
    quote=('verified' if q=='verified' else 'deferred' if 'defer' in q else 'impact' if 'impact' in q else
           'safety' if 'safety' in q else 'sale' if 'sale' in q else 'rate' if 'limit' in q else 'other')
    facts=('buys_5m','sells_5m','flow_wallets','seller_wallets','whale_wallets','whale_net_usd',
           'whale_dominance_pct','buy_share_pct','wash_pct','volume_5m','volume_windows',
           'volume_median_5m','liquidity_usd','change_5m','impact_pct','age_minutes','x_mentions',
           'x_independent','tg_mentions','tg_independent','dev_prior_launches','dev_rugs','dev_dumps',
           'top10_pct','lp_locked_pct','largest_pct','entry_quote_raw','return_quote_raw')
    return dict(cycle=r['cycle'],at=at,token=digest(c.mint),pool=digest(c.pair),dex=c.dex_id,
            asset='SOL' if c.quote_mint==pp.WSOL else 'USDC' if c.quote_mint==pp.USDC else 'other',
            reference=r['reference_only'],yes=r['yes'],approved=r['approved'],vetoes=r['vetoes'],
            faults=len(r['faults']),votes=sorted(votes),price=c.price,amount=r['amount'],
            age_s=round(at-c.observed_at,2),quote=quote,gap=quote_gap,
            quote_age=round(at-c.quote_at,2) if c.quote_at else None,
            flow_age=round(at-c.flow_at,2) if c.flow_at else None,
            recent=recent_sale(c,at),full=volume_complete(c,at),feed=flow,
            backup=bool(sep and re.match(r'^\d+ swaps',b)),creator=why,
            progress=[int(x) for x in queue.groups()] if queue else None,
            coverage={k:r.get(k+'_coverage') is True for k in ('volume','tg','dev','quote','x','migration')},
            values={k:e[k] for k in facts},paper_status=replay['status'],paper_yes=replay['yes'],
            paper_reasons=replay['reason_codes'],paper_approved=replay['approved'],
            paper_votes=sorted(existing_vote(replay)),paper_amount=replay['amount'])

def register(points, item, i):
    if not pp.market_ok(i) or item['reference'] or item['faults'] or not 0<=item['age_s']<=120:
        return
    votes=set(item['votes'])
    if 'POSITION_SIZER' not in votes:
        return
    cohorts=['first']
    if 'WHALE_TRACKER' in votes:cohorts.append('whale')
    if 'VOLUME_ANALYST' in votes:cohorts.append('volume')
    if {'WHALE_TRACKER','VOLUME_ANALYST'}<=votes:cohorts.append('both')
    if not item['vetoes'] and item['gap'] is not None:cohorts.append('clear')
    if item['approved']:cohorts.append('approved')
    for cohort in cohorts:
        key=cohort+'-'+item['token']
        points.setdefault(key, dict(group=cohort,token=item['token'],pool=item['pool'],at=item['at'],
            cycle=item['cycle'], instrument=i,price=item['price'], amount=item['amount'],gap=item['gap'],
            yes=item['yes'],approved=item['approved'],horizons={}))

def due(points, now):
    return [(p,h) for p in points.values() for h in HORIZONS
            if str(h) not in p['horizons'] and h<=now-p['at']<h+60]

def observe_prices(points, marks, now):
    for point,h in due(points, now):
        mark=marks.get(pp.identity(point['instrument']))
        if mark and h<=mark['at']-point['at']<h+60 and 0<=now-mark['at']<=30:
            point['horizons'][str(h)] = dict(observed=mark['at'],received=now,
                move=round(100*(mark['price_usd']/point['price']-1),6))

def should_requote(row, outcome):
    # Only a stale reference amount or changed paper allocation can require extra views.
    y=existing_vote(outcome)
    immutable=set(('RUG_GUARD','DEV_WATCHER','MIGRATION','WHALE_TRACKER','VOLUME_ANALYST','X_SENTIMENT','TG_SCANNER'))
    reasons=set(outcome['reason_codes'])
    return bool(outcome['status']=='rejected' and outcome['plan'] and
                'RUG_GUARD' in y and 'POSITION_SIZER' in y and len(y&immutable)>=5
                and abs(outcome['amount']-row['amount'])>1e-8 and
                reasons<={'risk_veto','quote_unavailable','route_risk','below_quorum'})

def current_rows(state, s, since, last):
    """Read only the current complete public cycles, including after journal roll-over."""
    if s.get("mode")!='live' or s.get('phase')!='watching' or s.get('cycle',0)<=last:
        return []
    cycle=s['cycle']
    wanted=min(500000,max(100000,120000*(cycle-last)))
    path=state/'decisions.jsonl'
    # Rotation can split a single vote batch across two segments. Never drop
    # the earlier votes just because the latest file has moved to a new page.
    def tail(path,limit):
        with path.open('rb') as f:
            size=os.fstat(f.fileno()).st_size
            start=max(0,size-limit)
            f.seek(start)
            if start:f.readline()
            return f.readlines(),size
    lines,size=tail(path,wanted)
    prev=path.with_suffix('.1.jsonl')
    if size < wanted and prev.is_file():
        lines=tail(prev,wanted-size)[0]+lines
    candidates=[]
    seen=set()
    for line in lines:
        r=json.loads(line,object_pairs_hook=pp.unique)
        if (r.get('at',0)<since or r.get('source')!='live' or not last<r.get('cycle',0)<=cycle):continue
        key=(r['at'],r['cycle'],r['mint'])
        if key not in seen:
            seen.add(key)
            candidates.append(r)
    matching=[(r['at'],r['mint']) for r in candidates if r['cycle']==cycle]
    expected=[(r['at'],r['mint']) for r in s['scans'] if r.get('at',0)>=since and r.get('source')=='live']
    if sorted(expected)!=sorted(matching):
        raise ValueError("batch incomplete")
    return sorted(candidates,key=lambda r:(r['cycle'],r['at']))

def fresh_workers(s, now):
    workers=s.get('workers',{})
    return (set(workers)==set(AGENTS) and len(set(w.get('pid') for w in workers.values()))==12
            and all(pp.number(w.get('heartbeat'),now-12,now+4) for w in workers.values()))

def initial(now, cycle):
    return dict(version=1,start=now,cutoff=CUTOFF,cycle=cycle,base_cycle=cycle,book=simbook.new_book(),
                reviews=[],events=[],pending=[],points={},errors={},rates={},rents={},accounts={},
                gaps=[],feeds=[],timing=[],run_ids=[],calls={},last=now,complete=False,
                wallet={},wallet_timeline=[],active_since=None,last_armed=None,rate_at=0,rent_at=0)

def note(d,key):
    d['errors'][key]=d['errors'].get(key,0)+1

def checkpoint(d,prices,now):
    d['calls']=dict(prices.calls)
    d['last']=now
    write(RUN/'study.json',d)

def log_account(d,s,a,now):
    if not a:return
    w={k:a.get(k) for k in ('armed','authorized','connected','pending','positions','fills',
                           'buys','sells','fees','lamports','cash','external_debits_usd')}
    w['healthy']=fresh_workers(s, now)
    if d['last_armed']!=w:
        d['wallet_timeline'].append(dict(at=now,**w))
        d['last_armed']=w
    d['wallet']=a

def monitor_cycle(d,s,rows,now):
    previous=d['cycle']
    if s['cycle']>previous+1:
        d['gaps'].append([previous,s['cycle']])
    run=digest(s.get('run_id',''))
    if run not in d['run_ids']:d['run_ids'].append(run)
    d['cycle']=s['cycle']
    sources=s.get('sources',{})
    timing=dict(cycle=s['cycle'],at=s['at'],healthy=fresh_workers(s,now),
                n=len(s['scans']),elapsed=round(s['at']-s.get('scan_started_at',s['at']),3),
                wait=round(now-s['at'],2),slots=s.get('interval',30),bad=s.get('fault_streak',0))
    d['timing'].append(timing)
    fields=('Trade samples','Volume','Creator','Telegram direct','Telegram groups','X allowance',
            'Repeat checks','Quote scheduling','Pool search','Route coverage','Flow search','Scan timing')
    d['feeds'].append(dict(cycle=s['cycle'],numbers={k:re.findall(r'\b\d{1,6}\b',sources.get(k,'')[:140])[:6]
                      for k in fields if isinstance(sources.get(k),str)}))
    if len(rows)!=len(s['scans']) and s.get('at',0)>=d['start'] and s['cycle']==previous+1:
        note(d,'batch coverage')

async def values(d,prices,a,now):
    fx=rates_from_account(a,now)
    if not fx and 0<=now-d['rates'].get('rates_at',0)<20:
        fx=d['rates']
    if not fx and now-d['rate_at']>=12:
        d['rate_at']=now
        try:fx=await prices.rates()
        except Exception:note(d,'rates unavailable')
    if fx:
        d['rates']=fx
        if 'start_rates' not in d:d['start_rates']=fx
    if now-d['rent_at']>=3600:
        d['rent_at']=now
        try:
            d['rents']=await prices.rents()
            d['rent_observed']=now
        except Exception:
            note(d,'rent unavailable')
            d['rent_at']=now-3300
    return fx

async def read_market(d,prices,instruments):
    try:
        async with asyncio.timeout(7):
            return await prices.marks(instruments)
    except Exception:
        note(d,'price observation unavailable')
        return {}

async def final_review(row, portfolio, decision, replacement=None, *, now):
    """Revalidate the same quote and the entire paper ballot at the new clock."""
    if bool(decision.get('refreshed')) != (replacement is not None):
        return False
    if not decision.get('approved') or not decision.get('guards_ok'):
        return False
    latest=await revote.evaluate(row,portfolio,now=now,replacement_candidate=replacement)
    return (latest['approved'] and latest['guards_ok'] and latest['amount']==decision['amount']
            and existing_vote(latest)==existing_vote(decision))


async def cycle(d, prices, s, a, rows, new):
    now=time.time()
    fx=await values(d,prices,a,now)
    book=d['book']
    waits=due(d['points'],now)
    urgent=[d['accounts'][m] for m in book['lots']]
    asks=urgent+[p['instrument'] for p,h in sorted(waits,key=lambda z:z[0]['at']+z[1])]
    inst={pp.identity(x):x for x in asks}
    marks=await read_market(d,prices,list(inst.values())[:30]) if inst else {}
    now=time.time()
    observe_prices(d['points'],marks,now)
    if not new and not urgent:return
    obs=dict(id=str(time.time_ns()),at=now,**fx,marks={i['mint']:marks[pp.identity(i)] for i in urgent
                         if pp.identity(i) in marks},entries=[],exits={})
    portfolio=simbook.to_portfolio(book,obs)
    requests=simbook.exit_requests(book,obs)
    for req in requests:
        mint=req['mint']
        try:
            obs['exits'][mint]=await prices.sell(d['accounts'][mint],req,obs['marks'][mint])
        except Exception:note(d,'sale quote unavailable')
    eligible=[]
    for row in rows:
        try:
            c,_=revote._original(row)
            i=pp.instrument(c)
            receipt=time.time()
            # The study acts at actual observation time, never a backdated market price.
            replay=await revote.evaluate(row,portfolio,now=receipt)
            renewed=None
            if (not requests and receipt-row['at']<=15 and should_requote(row,replay)
                    and s.get('next_scan_at',0)>receipt+17 and not a.get('pending')):
                repl=await pp.quotes.enrich_quotes(prices.client,c,Plan(**replay['plan']))
                if repl.quote_full:
                    renewed=repl
                    replay=await revote.evaluate(row,portfolio,now=time.time(),replacement_candidate=repl)
                else:note(d,'replacement quote unavailable')
            item=compact(c,row,replay)
            item['sim_delay']=round(time.time()-row['at'],2)
            d['reviews'].append(item)
            register(d['points'],item,i)
            if replay['approved'] and replay['guards_ok']:eligible.append((row,replay,i,renewed))
        except Exception as e:
            note(d,'invalid review '+type(e).__name__)
    if eligible and not requests:
        row,decision,i,renewed=max(eligible,key=lambda x:(x[1]['yes'],-x[0]['at']))
        try:
            # A new public market snapshot is required. No signer or route-builder is loaded.
            pp.need(time.time()-d.get('rent_observed',0)<=3900 and d['rents'])
            pp.need(0<=time.time()-row['at']<=25)
            # Give recent scanner traffic first access to the public rate budget.
            await asyncio.sleep(max(0,s['at']+2.5-time.time()))
            fresh=await read_market(d,prices,[i])
            mark=fresh.get(pp.identity(i))
            pp.need(mark is not None and mark['at']>=decision['at']-15)
            amount=simbook.entry_amount(book,obs,decision['amount'],d['rents']['165'])
            pp.need(amount>0)
            entry=await prices.buy(book,obs,row,decision,d['rents'],mark)
            plan=replace(Plan(**decision['plan']),amount=entry['unit_usdc']*obs['usdc_usd']/1e6)
            bounds=limits_for(portfolio)
            pp.need(estimated_round_trip_ok(plan,min_entry=bounds.min_entry,max_entry=bounds.max_entry))
            pp.need(await final_review(row,portfolio,decision,renewed,now=time.time()))
            obs['entries'].append(entry)
            d['accounts'][i['mint']]=i
        except Exception as e:
            note(d,'entry quote or eligibility unavailable')
    obs['at']=time.time()
    if obs['at']>=CUTOFF or (HERE/'end-study').exists():return
    result=simbook.step(book,obs)
    for e in result['events']:
        if e['action']=='BUY' and d['accounts'][e['mint']]['quote_mint']==pp.WSOL:
            result['book']['bridge_paid']=True
        d['events'].append({**e,'mint':digest(e['mint'])})
    for e in result['skipped']:note(d,'paper '+e['reason'])
    d['book']=result['book']
    if new:monitor_cycle(d,s,rows,obs['at'])

async def run():
    checked_paths()
    path=RUN/'study.json'
    start=time.time()
    s=read(STATE/'status.json')
    if start>=CUTOFF or (HERE/'end-study').exists():raise SystemExit('Window closed')
    if path.exists():
        d=read(path)
        pp.need(d['version']==1 and d['cutoff']==CUTOFF and not d['complete'])
        d['gaps'].append([d['cycle'],s.get('cycle')])
        note(d,'study resumed')
    else:
        pp.need(s.get('mode')=='live' and s['cycle']>=560)
        d=initial(start,s['cycle'])
    print('Paper only. Observation starts at cycle',d['base_cycle'],flush=True)
    async with httpx.AsyncClient(trust_env=False,follow_redirects=False,timeout=6) as client:
        prices=pp.Prices(client)
        prices.calls.update(d['calls'])
        last_obs=last_save=0
        failures=0
        while time.time()<CUTOFF and not (HERE/'end-study').exists():
            now=time.time()
            try:
                s=read(STATE/'status.json')
                if s.get('mode')!='live' or s.get('phase') not in ('scanning','watching'):
                    if now-d['last']>30:
                        note(d,'scanner unavailable')
                        checkpoint(d,prices,now)
                    await asyncio.sleep(2)
                    continue
                a=public_account(s,now,d['start'])
                log_account(d,s,a,now)
                new=s.get('phase')=='watching' and s['cycle']>d['cycle']
                polling=bool(d['book']['lots'] or due(d['points'],now))
                if new or (polling and now-last_obs>=10) or not last_obs:
                    rows=current_rows(STATE,s,d['start'],d['cycle']) if new else []
                    await cycle(d,prices,s,a,rows,new)
                    last_obs=time.time()
                if new or now-last_save>=12:
                    checkpoint(d,prices,time.time())
                    last_save=time.time()
                failures=0
            except Exception as ex:
                import traceback
                where=traceback.extract_tb(ex.__traceback__)[-1]
                note(d,'observer '+type(ex).__name__+' L'+str(where.lineno))
                failures+=1
                if failures>=5:
                    checkpoint(d,prices,time.time())
                    raise RuntimeError('Repeated observer issue') from None
            await asyncio.sleep(1.3)
        d['complete']=time.time()>=CUTOFF
        d['stopped']=time.time()
        checkpoint(d,prices,time.time())
        print('Paper window concluded',len(d['reviews']),len(d['events']),d['cycle'])

if __name__=='__main__':
    asyncio.run(run())
