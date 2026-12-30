"""PIP-35. Independent hourly state machine using the two original binary tapes."""
import array
import calendar
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal as D
from fractions import Fraction as F
import hashlib
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
CASES='843dd317f63edfc6348bad83d18ae661d346504cbff9f78bcac715cf7342d1c3'
LOCK='e5d543380970af8cf1c9d0f329a82d5962099feda827af4b6c68756470c7ecc0'
H=3600
COSTS=(('standard',20,3100),('stress',50,6200),('lower',10,310),('zero',0,0))
PERIOD={'majors':('2025-02','2026-08'), 'solana':('2025-07','2026-12')}
UTC=timezone.utc
def ensure(q,why):
    if not q: raise ValueError(why)
def load(rel,pin):
    blob=(LAB/rel).read_bytes()
    ensure(hashlib.sha256(blob).hexdigest()==pin,'changed '+rel)
    return blob
def digest(doc):
    body=json.dumps(doc,sort_keys=True,separators=(',',':'))+'\n'
    return hashlib.sha256(body.encode('ascii')).hexdigest()
def start(ym):
    return int(datetime.fromisoformat(ym+'-01').replace(tzinfo=UTC).timestamp())//H
def date(t):
    return datetime.fromtimestamp(t*H,UTC).strftime('%Y-%m')
def sign(v):
    return (v>0)-(v<0)
def symbols(meta):
    return meta['symbols']


def restrictions(snap,actual,contracts,end):
    ensure(not snap['halt'] and snap['stage']=='0','snapshot unavailable')
    ensure(set(snap['ticks'])==set(snap['min'])==set(contracts) and len(contracts)==14,'symbols')
    at=D(str(snap['receipt']))
    ensure(D('1798409100')<=at<D('1798409220') and int(at)>end,'snapshot timing')
    ensure([v['method'] for v in snap['attempts']]==['exchangeInfo','ticker/24hr'] and
           all(v['status']==200 and v['at']<=v['end']<=snap['done'] for v in snap['attempts']),'attempts')
    rows=[]
    ages=[]
    for sym in contracts:
        ts,bid,ask,bsz,asz=snap['ticks'][sym]
        age=at-D(ts)/1000
        ages.append(age)
        ensure(0<=age<=90 and D(ask)>=D(bid)>0 and min(D(bsz),D(asz))>0,'freshness')
        spread=(D(1)-D(bid)/D(ask))*10000
        floor=D(snap['min'][sym])
        rows.append(dict(symbol=sym,ask_to_bid_bp=format(spread,'.6f'),floor=str(floor),
                         principal_possible=floor<=D('0.62'),within_total_cap=floor<=D('0.80')))
    ensure(rows==actual,'order floors or spreads')
    return dict(floors={str(v):[a['symbol'] for a in rows if D(a['floor'])==v] for v in (1,5)},
                quote_age_seconds=[str(min(ages)),str(max(ages))],
                within_principal=sum(r['principal_possible'] for r in rows),
                within_cap=sum(r['within_total_cap'] for r in rows),
                no_floor=0, historical_floor_coverage='unknown',
                receipt_utc=datetime.fromtimestamp(float(at),UTC).isoformat(timespec='milliseconds'),
                spread_bps={r['symbol']:r['ask_to_bid_bp'] for r in rows})


def tape(group,pins):
    meta=json.loads(load('inputs/'+group+'.json',pins['json']))
    buf=array.array('d')
    buf.frombytes(load('inputs/'+group+'.bin',pins['bin']))
    if sys.byteorder!='little': buf.byteswap()
    origin=meta['start']//H
    n=meta['hours']
    ensure(meta['sha']==pins['bin'] and len(buf)==n*49 and meta['group']==group and
           meta['bar']=='open high low close quote count takerQuote','bar schema')
    ensure(origin+n==start(PERIOD[group][1]) and meta['end']==(origin+n)*H,'history bounds')
    # Rebuild OHLC columns directly. No imports of any experiment code or feature material.
    return meta,origin,{sym:tuple(buf[(j*n*7+k):((j+1)*n*7):7] for k in (0,2,3,4))
                        for j,sym in enumerate(symbols(meta))}


def decisions(series,origin,left,right):
    # Cross-rank with rational arithmetic based on the price strings, not the pre-scored floats.
    out={}
    for t in range(left,right,6):
        h=t-origin
        candidates=[]
        usable=0
        for sym,(_,_,close,turn) in series.items():
            if min(close[h-168:h])<=0 or not any(turn[h-6:h]) or not any(turn[h-30:h-6]):
                continue
            usable+=1
            first,three,last=(F(str(close[k])) for k in (h-168,h-73,h-1))
            if last>max(first,three):
                candidates.append((2*last/first+last/three, sym))
        if usable>=4 and candidates:
            out[t]=max(candidates,key=lambda c:c[0])[1]
    return out


def replay(series,origin,left,right,picks,delay,rate,penalty,exact=False):
    """Every decision happens before the bar at the same hour. A sale frees capacity next hour."""
    tag,bp,fee=rate
    eq=8_000_000
    slot=None
    missing=None
    events=Counter()
    logs=[]
    pending=0
    on_exit=0
    boundary=0
    for t in range(left,right):
        if t in picks:
            events['signals']+=1
            if slot is not None:
                events['taken']+=1
                pending+=int(t<slot[2])
            elif date(t)!=date(t+delay+96):
                events['late']+=1
            else:
                # Count integral cents fitting both independent ceilings.
                dollars=min(82*10000,eq//10)
                cents=min(62,(dollars-fee*2)//10000)
                if cents<42:
                    events['too_small']+=1
                else:
                    slot=(picks[t],t,t+delay,cents*10000)
        if not slot:
            continue
        sym,signal,entry,amount=slot
        if t<entry:
            continue
        opens,lows,_,_=series[sym]
        op=opens[t-origin]
        if op<=0:
            if t==entry:
                slot=None
                events['no_entry']+=1
                continue
            missing=dict(asset=sym,decision=signal*H,entry=entry*H,gap=t*H,amount=amount)
            events['unpriced']+=1
            break
        hit=t<entry+96 and lows[t-origin]<=opens[entry-origin]*.85
        if t!=entry+96 and not hit:
            continue
        reason='stop' if hit else 'time'
        events[reason]+=1
        on_exit+=int(t in picks)
        boundary+=int(date(t+1)!=date(t))
        ensure(entry==signal+delay and signal<entry<=t<=entry+96 and date(t)==date(signal) and
               (not logs or logs[-1][3]<signal*H),'chronology')
        if exact:
            ratio=F(str(op))/F(str(opens[entry-origin]))
            if hit: ratio=min(F(17,20),ratio)
            value=amount*ratio*F((10000-bp)**2*(10000-penalty),10**12)
        else:
            ratio=op/opens[entry-origin]
            if hit: ratio=min(.85,ratio)
            value=amount*(1-bp/10000)**2*(ratio*((10000-penalty)/10000))
        net=int(value)-2*fee-amount
        eq+=net
        drag=int(amount*ratio)-amount-net
        logs.append([signal*H,sym,entry*H,t*H,reason,amount,net,eq,drag])
        slot=None
    ensure(slot is None or missing is not None,'position crossed end')
    result=dict(adverse=penalty,audit=dict(events),bp=bp,costs=sum(v[-1] for v in logs),
                delay=delay,fees=tag,flat=fee,missing=missing,n=len(logs),
                net=None if missing else eq-8_000_000,partial=eq-8_000_000,rows=logs)
    return result,dict(skipped_pending=pending,signals_on_exit=on_exit,exits_last_hour=boundary)


def root_control(z,old,mode):
    prior=[r for r in old['portfolios'] if r['policy']==mode and r['division']=='no_split'
           and r['scenario']==z['fees']]
    ensure(len(prior)==1,'original path selection')
    v=prior[0]
    ensure(v['net']==z['net'] and v['closes']==z['n'] and v['cost']==z['costs'],'original control')
    ensure([r[:5]+r[6:9]+[r[10]] for r in v['trades']]==z['rows'],'original ledger')


def review(group,mode,series,origin,old,record):
    left,right=map(start,PERIOD[group])
    ensure(left==start(old['months'][0]['asof']) and right==start(old['months'][-1]['end']),'test range')
    if mode=='exclude':
        series={k:v for k,v in series.items() if k!='ZECUSDT'}
        ensure(len(series)==6,'exclusion')
    picks=decisions(series,origin,left,right)
    summaries=[]
    for delay in (1,2,7):
        h=record[group,mode,delay]
        saved=h['cases']
        ensure(len(saved)==24,'incomplete grid')
        calc=lambda fee,adverse,exact=False:replay(series,origin,left,right,picks,delay,fee,adverse,exact)
        jobs=[(COSTS[0],p) for p in range(21)]+[(terms,0) for terms in COSTS[1:]]
        for i,(terms,p) in enumerate(jobs):
            test,extra=calc(terms,p)
            if test!=saved[i]:
                changes=[k for k in test if test[k]!=saved[i][k]]
                mismatch=next(((r,q) for r,q in zip(test['rows'],saved[i]['rows']) if r!=q),None)
                raise ValueError((group,mode,delay,terms,p,changes,mismatch))
            if delay==1 and p==0 and terms!=COSTS[-1]:
                root_control(test,old,mode)
            if i==0:
                summary=extra
        base=saved[0]
        nets=[v['net'] for v in saved[:21]]
        first=next((i for i,n in enumerate(nets) if n<0),None)
        last=next((i for i in range(20,-1,-1) if nets[i]>0),None)
        ensure((first,last,sum(b>a for a,b in zip(nets,nets[1:])))==
               (h['first_loss'],h['last_gain'],h['rises']),'grid direction')
        fixed_edges=[]
        if base['net']>0:
            threshold=h['threshold']
            additional=F(base['net'],2*base['n'])
            add=(additional.numerator-1)//additional.denominator
            ensure(add==threshold['max_extra'] and threshold['status']=='positive','strict boundary')
            for f in (add,add+1):
                actual=calc(('marginal',20,3100+f),0)[0]
                same=[r[:6] for r in actual['rows']]==[r[:6] for r in base['rows']]
                fixed_edges.append(dict(extra=f,actual_n=actual['n'],actual_net=actual['net'],
                    fixed_net=base['net']-2*f*base['n'],digest=digest(actual),unchanged=same))
            ensure(fixed_edges==threshold['check'],'marginal records')
        else:
            ensure(h['threshold']=={'status':'no positive room'},'negative margin')
        exact={}
        for p in (0,11,12,20):
            q=calc(COSTS[0],p,True)[0]
            ensure(sign(q['net'])==sign(nets[p]),'rounding sign change')
            exact[p]=q['net']
        summary.update(group=group,mode=mode,delay_hours=delay,n=base['n'],standard_micro=base['net'],
                       ticket_range=[min(t[5] for t in base['rows']),max(t[5] for t in base['rows'])],
                       loss_bps=first,last_positive_bps=last,flat_bps=[i for i,n in enumerate(nets) if n==0],
                       adverse_grid_micro=nets,decimal_price_micro=exact,fixed_extra_per_side=fixed_edges,
                       events=base['audit'],all_24_closed_rows=sum(v['n'] for v in saved),
                       missing_cases=sum(v['missing'] is not None for v in saved))
        summaries.append(summary)
    return summaries


def main():
    case=json.loads(load('economics/Cases.json',CASES))
    lock=json.loads(load('economics/Protocol.json',LOCK))['plan']
    for f,pin in lock['files'].items():
        load('economics/'+f,pin)
    second=json.loads(load('round2b/Protocol.json',lock['protocol']))['design']
    first=json.loads(load('protocol.json',second['parent']))['data']
    receipt=json.loads(load('round2b/r01/receipt.json',lock['receipt']))
    ensure(receipt['protocol']==lock['protocol'] and case['standard']==list(COSTS[0]),'case binding')
    previous=json.loads(load('round2b/r01/results.json',receipt['output']))['outcome']
    ensure(second['scenarios']==[list(c) for c in COSTS[:3]] and second['seed']==8_000_000 and
           first['hours'][9]==96,'fees and duration')
    expected={(g,m,d) for g,m in [('majors','fixed'),('majors','exclude'),('solana','fixed')]
              for d in (1,2,7)}
    cases={(h['group'],h['mode'],h['delay']):h for h in case['histories']}
    ensure(len(case['histories'])==9 and set(cases)==expected,'all paths')
    details=[]
    names=[]
    for group in PERIOD:
        meta,origin,series=tape(group,first['sources'][group])
        names.extend(symbols(meta))
        for mode in (['fixed','exclude'] if group=='majors' else ['fixed']):
            details.extend(review(group,mode,series,origin,previous[group],cases))
        del series
    snapshot=json.loads(load('field/0.json',lock['snapshot']))
    cross=restrictions(snapshot,case['floors'],names,max(start(v[1])*H for v in PERIOD.values()))
    return dict(cases_sha=CASES,protocol_sha=LOCK,scope_sha=hashlib.sha256((HERE/'Scope.md').read_bytes()).hexdigest(),
                independent_code_sha=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                assumed_horizons=PERIOD,order_snapshot=cross,matched_cases=len(details)*24,
                matched_rows=sum(v['all_24_closed_rows'] for v in details),histories=details)


if __name__=='__main__':
    doc=main()
    b=(json.dumps(doc,indent=2)+'\n').encode()
    target=HERE/'receipt.json'
    if sys.argv[1:]==['--record']:
        with target.open('xb') as f:f.write(b)
    elif sys.argv[1:]==['--check']:
        ensure(target.read_bytes()==b,'changed receipt')
    else:
        ensure(not sys.argv[1:],'mode')
    print('Independent replay',doc['matched_cases'],'cases',doc['matched_rows'],'rows',hashlib.sha256(b).hexdigest())
