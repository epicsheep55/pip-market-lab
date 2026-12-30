"""PIP-622. One isolated shortlist. The only entry points require a caller-supplied scanner.
No credential, external client, installed application, progress pins or file enrollment.
"""
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import asyncio
import json
import re
import time

def need(ok):
    if not ok: raise ValueError('observation proof incomplete')

def ms(t):
    if t is None:return None
    need(type(t) in (int,float) and t>0)
    return int(Decimal(str(t))*1000)

def codes(r):
    # Preserve the exact in-memory reasons for comparison by digest, never the raw texts.
    out=[]
    for v in r.votes:
        need(set(v)=={'agent','vote','reason','confidence'} and re.fullmatch('[A-Z_]{3,24}',v['agent']))
        need(v['vote'] in ('YES','NO') and type(v['confidence']) is int and 0<=v['confidence']<=100)
        need(type(v['reason']) is str and v['reason'].strip())
        out.append(dict(agent=v['agent'],vote=v['vote'],confidence=v['confidence'],
                        reason_sha256=sha256(v['reason'].encode('utf8')).hexdigest()))
    return out

def budget(s,c,plan):
    if not c.quote_full:return None
    debit=Decimal(c.entry_quote_raw)*max(Decimal(1),Decimal(str(c.quote_usdc_price)))
    minimum=Decimal(c.return_quote_raw)*min(Decimal(1),Decimal(str(c.quote_usdc_price)))
    fees=Decimal(str(plan.gas_usd))*2_000_000
    return dict(gross_minimum_micro=c.return_quote_raw,net_micro=str(minimum-fees),raw_debit_micro=str(debit),
                fee_assumption_micro=str(fees),immediate_floor=str(debit*Decimal('.95')),
                clears_reference=minimum-fees>=debit*Decimal('.95'),actual_charges=None,setup=None)

def chain(v,s,rec):
    """Re-bind original source, full ballots, numerical receipts and both clocks before stripping IDs."""
    f=s.f
    need(not s.halt and not f.stop and f.position==rec['position']==1)
    need(s.open_disarmed and v['disarmed']() and len(s.info)==len(f.cuts)==1)
    h=s.info[0]['health']
    need(h['state'] in ('partial','selected') and h.get('invalid',0)==0)
    n=len(s.source_rows)
    need(1<=n<=3 and n==h['ranked']==len(s.binding)==len(rec['rows'])==len(s.details)==len(s.diagnostics))
    need(h['slots']==','.join(str(i+1) for i in range(n)))
    need(type(h.get('selected',n)) is int and h.get('selected',n)==n)
    if h['state']=='selected':
        need(type(h.get('expired',0)) is int and h.get('expired',0)==0)
    need(len(s.names)==n*2)
    keep=f.folder/'Cut01.json'
    need(v['sha'](keep)==f.cuts[0]['digest'])
    cut=json.loads(keep.read_bytes())
    need(cut['original']==s.cut_cache and cut['previous']==v['sha'](f.folder/'Research.json'))
    need(cut['position']==1 and cut['assigned_slots']==rec['assigned_slots']==list(f.enrolled_slots))
    need(rec['screen_us']==cut['screen_us'] and rec['enrolled_us']==cut['enrolled_us'])
    need(f.start_us<=rec['screen_us']<=rec['enrolled_us']<=rec['review_us']<=rec['batch_publish'][0]//1000<f.until_us)
    need(rec['screen_ns']<=rec['enrolled_ns']<=rec['review_ns']<=rec['batch_publish'][1])
    for a,b in zip(f.requests,f.requests[1:]):
        need(b['send_wall_ns']-a['send_wall_ns']>=2_125_000_000 and b['send_ns']-a['send_ns']>=2_125_000_000)
    previous=rec['review_us']*1000,rec['review_ns']
    rows=[]
    proofs=[]
    for i,x in enumerate(s.binding):
        slot=i+1
        base=s.source_rows[i]
        c,plan,d=x['token'],x['plan'],x['decision']
        trace,detail,diag,earlier=rec['rows'][i],s.details[i],s.diagnostics[i],cut['original'][i]
        original=earlier['original']
        need(x['slot']==diag['slot']==detail['slot']==trace['slot']==original['slot']==slot)
        need(previous[0]<=x['at'][0]<=x['done'][0]<=rec['batch_publish'][0] and
             previous[1]<=x['at'][1]<=x['done'][1]<=rec['batch_publish'][1])
        previous=x['done']
        need(base==(x['previous'].mint,x['previous'].pair)==(c.mint,c.pair) and c.source=='live')
        need(c.observed_at==x['previous'].observed_at and c.price==x['previous'].price)
        need(s.names[c.mint]==trace['coin']==original['coin']==2*i+1)
        need(s.names[c.pair]==trace['pool']==original['pool']==2*i+2)
        need(c.mint!=c.pair and v['checks'].mint_address(c.mint) and v['checks'].mint_address(c.pair))
        at=x['at'][0]/1e9
        double=v['ballot_reader'].validate(c,plan,d,at,v['REFERENCE'])
        need(double==x['review'] and d.binding==(c,plan) and d.approved is False and not d.faults)
        need(plan==v['make_plan'](c,v['REFERENCE']) and double['amount']==trace['amount']==original['amount']==diag['target_10'])
        need(x['admission']==diag['reason']==earlier['inputs']['reason'] and double['yes']==diag['yes']==d.yes<=9)
        need(diag['votes']=={r['agent']:r['vote']=='YES' for r in d.votes} and len(diag['votes'])==12)
        roles=['MIGRATION','RUG_GUARD','MACRO_CHIEF']
        votes=[dict(agent=k,vote='YES' if diag['votes'][k] else 'NO') for k in roles]
        need([double[k] for k in ('migration','rug','macro')]==[diag['votes'][k] for k in roles])
        need(set(d.vetoes)=={k for k in roles[1:] if not diag['votes'][k]})
        signals=diag['flags']
        passed=all(z['vote']=='YES' for z in votes)
        migration=(c.migration_verified is True and c.migration_source==v['migration']._SOURCE and
                   c.migration_mint==c.mint and c.migration_pool==c.pair)
        priced=detail['fresh_all']
        indicator=budget(s,c,plan)
        sent=[p for p in f.requests if p['slot']==slot]
        need(trace['started']==bool(sent) and detail['dispatches']==len(sent))
        if priced:
            legs=detail['reviewed_legs']
            a,b=sent
            need(trace['attempt']['event']=='pair' and trace['attempt']['checks_ok'] and trace['attempt']['fresh_now'])
            need(trace['preflight'] and slot in rec['assigned_slots'] and x['admission']=='assigned')
            need(not detail['independent_hold'] and a['kind']=='entry' and b['kind']=='sale')
            need(a['status']==b['status']==200 and a['bps']==b['bps']==74 and len(legs)==2)
            need(trace['amount']==a['amount']==c.entry_quote_raw==500000)
            need(b['amount']==c.tokens_quote_raw==legs['entry']['minimum']==detail['entry_minimum'])
            need(c.return_quote_raw==legs['sale']['minimum']==trace['attempt']['minimum'])
            need(a['send_us']>=rec['enrolled_us'] and 0<=b['send_us']-a['send_us']<=12_000_000)
            need(0<=b['send_ns']-a['send_ns']<=12_000_000_000)
            need(c.quote_full and v['quote_problem'](c,plan,at)=='' and indicator is not None)
        if passed:
            need(priced and not d.vetoes and migration and v['market'](c,at) and indicator['clears_reference'])
            need(all(signals.get(k) is True for k in ('mint','report','safety','migration','macro','rate','usd_mark','recent_sale','tape_checked')))
            need(not signals.get('adverse') and not v['warning'](c))
        # The projection covers the complete original shortlist only. Retain partial feed flags separately.
        rows.append(dict(i=i,cycle=1,asset=trace['coin'],pool=trace['pool'],
                         at_ms=x['at'][0]//1_000_000,market_ms=ms(c.observed_at),migration_ms=ms(c.migration_at),
                         dex='pumpswap' if c.dex_id=='pumpswap' else 'other',confirmed=c.migration_verified is True,
                         source=c.migration_source==v['migration']._SOURCE,same_mint=c.migration_mint==c.mint,
                         same_pool=c.migration_pool==c.pair,covered=True,votes=votes,veto=bool(d.vetoes)))
        proofs.append(dict(slot=slot,asset=trace['coin'],pool=trace['pool'],ballot=codes(d),tally=d.yes,
                           checked=double,vetoes=list(d.vetoes),faults=len(d.faults),approved=False,
                           at_ns=x['at'],done_ns=x['done'],reference_budget_micro=10_000_000,amount=trace['amount'],
                           size_eight=diag['target_8'],leg_verified=priced,immediate=indicator,
                           original_market=ms(c.observed_at),migration=ms(c.migration_at),quote_ms=ms(c.quote_at),
                           reverse_ms=ms(c.exit_quote_at),verifiable_migration=migration))
    return rows,proofs

def verify_clock(v,s,doc,reviewed,kind):
    parsed=v['chronology'].verify(v['obj'](doc),reviewed,synthetic=kind=='synthetic')
    good=[]
    for i,(r,x) in enumerate(zip(doc['rows'],s.binding,strict=True)):
        stamp=x['at'][0]
        tok=x['token']
        identity=(r['dex']=='pumpswap' and all(r[k] for k in ('confirmed','source','same_mint','same_pool','covered')))
        ballot=all(val['vote']=='YES' for val in r['votes']) and not x['decision'].vetoes
        times=[tok.observed_at,tok.migration_at]
        if identity and ballot and all(t is not None and 0<=Decimal(stamp)/10**9-Decimal(str(t))<=90 for t in times):
            good.append(i)
    need(parsed['matching']==good and parsed['first']==(good[0] if good else None))
    if good:
        p=s.binding[good[0]]
        c=p['token']
        age=Decimal(reviewed)/1000-min(Decimal(str(c.observed_at)),Decimal(str(c.migration_at)))
        need(parsed['expired']==(age>90))
        if not parsed['expired']:need(parsed['accepted_index']==good[0])
    if kind=='synthetic':
        # The old synthetic interface cannot award an observation.
        other=v['exercise_timing'](v['obj'](doc),v['obj'](parsed),reviewed)
        need(all(other[k]==parsed[k] for k in ('matching','first','rejected','expired','accepted_index')))
    return parsed

def final_review(v,s,rows,folder,lo,hi,stamp,kind):
    need(stamp[0]//1000>=hi and v['disarmed']() and s.open_disarmed)
    need(len(s.info)==1 and s.info[0]['health']['state']=='selected' and not s.halt)
    need(len(s.binding)==len(s.source_rows)==len(rows)==s.info[0]['health']['ranked'])
    doc=dict(start_ms=lo//1000,end_ms=hi//1000,captured_ms=stamp[0]//1_000_000,kind=kind,rows=rows,
             complete=True,no_rotation=True,reference_only=True,disarmed_before=True,disarmed_after=True,unreadable=0)
    snap=v['store'](folder/'Ordered.json',doc)
    need((folder/'Ordered.json').read_bytes()==v['obj'](doc))
    first=verify_clock(v,s,doc,time.time_ns()//1_000_000,kind)
    # First full pass after sealing, then a second decision at the actual later clock.
    read=v['exact_clock']()
    need(read[0]>=stamp[0] and read[1]>=stamp[1])
    final=verify_clock(v,s,doc,read[0]//1_000_000,kind)
    need(first['matching']==final['matching'])
    h=v['store'](folder/'Reviewed.json',final)
    end=v['exact_clock']()
    need(end[0]>=read[0] and end[1]>=read[1])
    need(abs((end[0]-stamp[0])-(end[1]-stamp[1]))<100_000_000)
    need(v['sha'](folder/'Ordered.json')==snap and v['sha'](folder/'Reviewed.json')==h)
    check_end=verify_clock(v,s,doc,(end[0]+999999)//1_000_000,kind)
    need(final['accepted_index']==check_end['accepted_index'])
    # Finish all rereads, negative challenges and late checks before taking a
    # conservative completion stamp. A preliminary selection is never a release.
    need(not external_stop(folder) and v['disarmed']())
    first_deadline=None
    original=None
    if final['accepted_index'] is not None:
        x=s.binding[final['accepted_index']]
        token=x['token']
        oldest=min(Decimal(str(token.observed_at)),Decimal(str(token.migration_at)))
        first_deadline=int(oldest*1_000_000_000)+90_000_000_000
        original=x['at']
    finish=v['exact_clock']()
    need(finish[0]>=end[0] and finish[1]>=end[1])
    need(abs((finish[0]-stamp[0])-(finish[1]-stamp[1]))<100_000_000)
    if first_deadline is not None:
        need(max(finish[0],original[0]+finish[1]-original[1],
            stamp[0]+finish[1]-stamp[1],read[0]+finish[1]-read[1])<=first_deadline)
    return final,dict(snapshot=snap,review=h,seal_ns=stamp,decision_ns=read,after_ns=end,completed_ns=finish)

def external_stop(directory):
    return (directory/'STOP').exists() or (directory.parent/'STOP').exists()

async def collect(v,folder,pre,backend,*,synthetic):
    """Exactly one position. A missing or failed observation is terminal."""
    lo,hi=pre['start_us'],pre['until_us']
    need(type(synthetic) is bool and synthetic is pre['synthetic'])
    need(hi-lo==30_000_000 and lo%1000==0 and v['disarmed']())
    need(not external_stop(folder) and json.loads((folder/'Research.json').read_bytes())==pre)
    need(not (folder/'Observations.json').exists())
    if synthetic:
        need(type(backend) is v['httpx'].MockTransport)
    else:
        need(type(backend) is v['httpx'].AsyncHTTPTransport and folder==v['HERE']/'one')
        need(time.time_ns()//1000<lo)
    initial=v['exact_clock']()
    if not synthetic:
        await asyncio.sleep(max(0,(lo*1000-initial[0])/1e9)+.002)
    f=v['Fence'](backend,lo,hi,folder,offline=synthetic)
    rec=None
    rows=None
    details=[]
    why=None
    kind='synthetic' if synthetic else 'retained'
    async with v['session'](f) as client:
        s=v['Study'](f,client)
        try:
            now=v['exact_clock']()
            need(0<=now[0]-initial[0] and 0<=now[1]-initial[1])
            need(abs((now[0]-initial[0])-(now[1]-initial[1]))<100_000_000)
            need(f.open() and hi-v['us']()>5_000_000)
            async with asyncio.timeout(min(29.95,(hi-v['us']()-15_000)/1e6)):
                rec=await s.collect(1)
        except Exception as exc:
            why='timed_out' if isinstance(exc,TimeoutError) else 'incomplete_'+f.phase
            s.end(1,why)
            rec=s.rescue(1)
        if not why:
            if s.halt:why=s.halt['reason']
            elif f.stop or external_stop(folder):why='stopped'
            elif not rec.get('rows'):why='empty'
            else:
                try:
                    rows,details=chain(v,s,rec)
                    if s.info[0]['health']['state']!='selected':
                        why='partial_sources'
                except Exception:
                    if synthetic:raise
                    why='unverified_origin'
    # This closes the only client. Independent checking never makes a request.
    dossier=dict(origin=initial,protocol=v['sha'](folder/'Research.json'),cycle=rec,requests=f.requests,
           counts=dict(f.counters),codes=dict(f.states),guards=dict(f.rejects),problems=dict(f.problems),
           cuts=f.cuts,discovery=s.info,details=s.details,diagnostics=s.diagnostics,full_ballots=details,
           halt=why,synthetic=synthetic,orders=0,unfunded=True)
    source=v['store'](folder/'Observations.json',dossier)
    ends=v['exact_clock']()
    outcome=dict(observations=source,synthetic=synthetic,hold=why,protocol=dossier['protocol'],
            verified_review=False,prices_verified=0,market_matches=0,market_credit=0,orders=0,
            diagnostic_pairs=sum(bool(d.get('leg_verified')) for d in details),
            eligible_sales=0,actual_charges=None,price_credit=0,cost_credit=0,
            check=None,wire_close_ns=ends,entry_requests=f.counters['entry'],sale_requests=f.counters['sale'])
    if why is None:
        try:
            # Charge the whole original observation, including the time before cleanup.
            remaining=(hi*1000-ends[0])/1e9
            if remaining>0:await asyncio.sleep(remaining+.002)
            stamp=v['exact_clock']()
            need(ends[1]<=stamp[1] and ends[0]<=stamp[0] and stamp[0]>=hi*1000)
            need(0<=stamp[1]-initial[1] and abs((stamp[0]-initial[0])-(stamp[1]-initial[1]))<100_000_000)
            need(not external_stop(folder) and v['disarmed']() and source==v['sha'](folder/'Observations.json'))
            again,proof=chain(v,s,rec)
            need(rows==again and details==proof and v['obj'](dossier)==(folder/'Observations.json').read_bytes())
            checked,pin=final_review(v,s,rows,folder,lo,hi,stamp,kind)
            need(not external_stop(folder) and v['disarmed']())
            outcome.update(verified_review=True,prices_verified=sum(d['leg_verified'] for d in details),
                           market_matches=len(checked['matching']),selected=checked['accepted_index'],
                           expired=checked['expired'],check=pin)
        except Exception:
            if synthetic:raise
            outcome['hold']='independent_review_incomplete'
    status=v['store'](folder/'Outcome.json',outcome)
    return outcome,status
