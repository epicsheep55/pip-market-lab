"""PIP-30/31 independent rolling selector audit. No writes outside this folder."""
from pathlib import Path
from datetime import datetime,UTC
from math import floor
from collections import Counter,defaultdict
from unittest.mock import patch
from itertools import product
import csv,json,hashlib,sys,copy,difflib
HOME=Path(__file__).resolve().parent
LAB=HOME.parents[1]
ROUND=LAB/'round2b'
RUN=ROUND/'r01'
PREVIOUS=LAB/'round2'
PIN='5ac58f8d8a5793cc24c6da6b0f23cd46cc1b58baeb8fdec22023326dd43d5f64'
OLD='94b7f1b1206bf0b8973ec2c2e196266b3156f5042c051d6124293b8c7b913392'
PIN1='a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0'
sys.path.insert(0,str(HOME.parent/'raceaudit'))
import replay as independent
groups={'majors':(2024,8,24),'solana':(2025,1,23)}
terms={'standard':(20,3100),'stress':(50,6200),'lower':(10,310)}
holds=(24,12,24,12,48,12,24,24,12,96,24,24,96)
modes=('cash','fixed','leader','positive','resilient','proof','retire','exclude')
splits=['no_split','immediate','delayed','marginal20','example_fit']
arms=range(1,13)
def stamp(t): return datetime.fromtimestamp(t,UTC).isoformat()
def utc(ym): return int(datetime.fromisoformat(ym+'-01T00:00:00+00:00').timestamp())
def encode(obj): return (json.dumps(obj,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def sha(b): return hashlib.sha256(b).hexdigest()
def h(p): return sha(p.read_bytes())
def read(p): return json.loads(p.read_bytes())
def export(name,rows):
    with (HOME/name).open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
def write(name,object_):
    (HOME/name).write_bytes((json.dumps(object_,indent=2,sort_keys=True)+'\n').encode())
def calendar(g):
    year,month,count=groups[g]
    return ['%04d-%02d'%(year+(month-1+t)//12,(month-1+t)%12+1) for t in range(count+1)]
def check_sources():
    assert h(ROUND/'Protocol.json')==PIN and h(PREVIOUS/'Protocol.json')==OLD and h(LAB/'protocol.json')==PIN1
    frozen=read(ROUND/'Protocol.json')
    for directory in [ROUND,PREVIOUS]:
        spec=read(directory/'Protocol.json')['design']
        assert spec['parent']==PIN1 and spec['seed']==8000000 and spec['money']=='microdollars'
        assert spec['policy']==list(modes) and spec['splits']==splits and spec['scenarios']==[[k,*v] for k,v in terms.items()]
        for name,digest in spec['check'].items(): assert h(directory/name)==digest
    parent=read(LAB/'protocol.json')['data']
    assert h(LAB/'Study.md')==parent['spec'] and h(LAB/'teams/mood/daily.csv')==parent['mood']
    for name,digest in parent['rules'].items(): assert h(LAB/'engine'/name)==digest
    for g in groups:
        for k,digest in parent['sources'][g].items(): assert h(LAB/'inputs'/(g+'.'+k))==digest
    for name in ('logic.py','test_logic.py'): assert h(ROUND/name)==h(PREVIOUS/name)
    assert (ROUND/'Plan.md').read_bytes().startswith((PREVIOUS/'Plan.md').read_bytes().rstrip())
    a,b=[(p/'run.py').read_text(encoding='utf-8').splitlines() for p in (PREVIOUS,ROUND)]
    change=[line for line in difflib.ndiff(a,b) if line[:2] in ('- ','+ ')]
    assert len(change)==7 and all(any(x in line for x in ('pid','parent','launcher',"receipt['sha']")) for line in change)
    rec=read(RUN/'receipt.json')
    assert frozen['time_ns']<rec['started']<rec['ended'] and rec['protocol']==PIN and h(RUN/'results.json')==rec['output']
    common=min(t['end'] for t in rec['workers'])-max(t['begin'] for t in rec['workers'])
    assert common==rec['common_ns'] and common>0 and rec['overlap']==12
    assert sorted(t['worker'] for t in rec['workers'])==list(arms)
    assert len({t['pid'] for t in rec['workers']})==len({t['launcher'] for t in rec['workers']})==12
    earlier=[]
    paths=[]
    for worker in rec['workers']:
        i=worker['worker']
        assert rec['started']<=worker['begin']<worker['end']<=rec['ended']
        assert worker['launcher'] in (worker['pid'],worker['parent'])
        p=RUN/('arm-%02d.json'%i)
        assert h(p)==worker['sha'] and read(p)['policy']==PIN
        old=PREVIOUS/'r01'/p.name
        if old.is_file():
            assert read(old)['policy']==OLD
            assert old.read_bytes().replace(OLD.encode(),PIN.encode())==p.read_bytes()
            earlier.append(i)
        paths.append(dict(arm=i,artifact=p.relative_to(LAB).as_posix(),pid=worker['pid'],launcher=worker['launcher'],
                          parent=worker['parent'],begin=worker['begin'],end=worker['end'],sha=worker['sha'],earlier_match=i in earlier))
    assert sorted(earlier)==[i for i in arms if i!=10]
    export('workers.csv',paths)
    return {'pin':PIN,'plan_frozen_utc':stamp(frozen['time_ns']/1e9),'scoring_started_utc':stamp(rec['started']/1e9),
            'result_sha256':rec['output'],'receipt_sha256':h(RUN/'receipt.json'),'prior_matching_arms_ignoring_plan_id':sorted(earlier),
            'prior_run_changes':change,'worker_count':12,'common_wall_clock_interval_ns':common,'parent':PIN1,
            'feature_helper_sha256':h(HOME.parent/'raceaudit/replay.py'),'original_round2a':OLD}

def money(ticket,ratio,cost):
    bps,fee=terms[cost]
    return floor(ticket*((10000-bps)/10000)**2*ratio)-ticket-2*fee

def monthly(g,arm,features,tape,base,month,end,cost):
    # Recreate a fresh monthly rehearsal, preserving only fully observed exits.
    left,right=[(utc(d)-base)//3600 for d in (month,end)]
    clock=lambda j:base+j*3600
    fee=terms[cost][1]
    sol=tape['SOLUSDT' if g=='majors' else 'SOLUSDC']
    benchmark=money(620000,sol[right-1][0]/sol[left+1][0],cost)
    wallet=peak=8000000
    draw=0
    events=Counter()
    rows=[]
    outstanding=None
    free=left
    for t,sym in features:
        assert left<=t<right and t%6==0
        events['reviews']+=1
        if not sym: continue
        events['signals']+=1
        if t<free:
            events['overlap']+=1
            continue
        a=t+1
        b=a+holds[arm-1]
        if b>=right:
            events['window_end']+=1
            continue
        amount=min(62,(min(wallet//10,820000)-2*fee)//10000)*10000
        if amount<420000:
            events['too_small']+=1
            continue
        series=tape[sym]
        paid=series[a][0]
        if paid==0:
            events['no_entry']+=1
            continue
        for k in range(a,b+1):
            price,_,low,*_=series[k]
            if not price:
                outstanding=dict(asset=sym,decision=clock(t),entry=clock(a),unknown=clock(k),size=amount)
                events['unpriced']+=1
                break
            if k==b:
                why='time'
                multiple=price/paid
                break
            if low<=.85*paid:
                why='stop'
                multiple=price/paid if price<.85*paid else .85
                break
        if outstanding: break
        assert left<=t<a<=k<=b<right and (not rows or rows[-1][3]<clock(t))
        gain=money(amount,multiple,cost)
        assert amount+2*fee<=min(wallet//10,820000)
        wallet+=gain
        peak=max(peak,wallet)
        draw=max(draw,peak-wallet)
        events[why]+=1
        free=k+1
        rows.append([clock(t),sym,clock(a),clock(k),why,amount,round(multiple,12),gain,wallet])
    gains=[v[7] for v in rows]
    assert sum(gains)==wallet-8000000
    info={'net':None if outstanding else sum(gains),'n':len(gains),'draw':draw,'wins':sum(g>0 for g in gains),
          'hold_sol':benchmark,'closed_net':sum(gains),'unresolved':outstanding,'audit':dict(events),
          'best':max([0]+gains),'hash':sha(encode(rows))}
    return info,rows

def rehearse(g,detail,gaps):
    base,tape,feed,stats=independent.load(g)
    labels=calendar(g)
    symbols=list(tape)
    assert symbols==sorted(symbols)
    results={}
    reviewed=closed=unresolved=0
    max_last_exit=-10**9
    for arm in range(1,14 if g=='majors' else 13):
        expected=[]
        by_month=defaultdict(list)
        for t,ranked in feed:
            s=next((x for x in ranked[(10 if arm==13 else arm)-1] if arm!=13 or x!='ZECUSDT'),None)
            expected.append([t,symbols.index(s) if s else None])
            by_month[stamp(base+3600*t)[:7]].append((t,s))
        doc=read(RUN/('arm-%02d.json'%(10 if arm==13 else arm)))
        worker=next(x for x in doc['baskets'][g] if x['id']==arm)
        assert expected==worker['picks'] and worker['group']==g
        assert len(worker['history'])==len(labels)-1
        results[arm]=[]
        for seq,(start,end) in enumerate(zip(labels,labels[1:])):
            values={}
            assert len(by_month[start])==(utc(end)-utc(start))//21600
            for tag in terms:
                values[tag],rows=monthly(g,arm,by_month[start],tape,base,start,end,tag)
                result=values[tag]
                reviewed+=1
                closed+=len(rows)
                if rows:
                    max_last_exit=max(max_last_exit,rows[-1][3]-utc(end))
                if result['unresolved']:
                    unresolved+=1
                    if tag=='standard':
                        gap=result['unresolved']
                        gaps.append({'basket':g,'arm':arm,'month':start,'asset':gap['asset'],'entry_utc':stamp(gap['entry']),
                                     'unknown_utc':stamp(gap['unknown']),'closed_before':len(rows),'partial_net':result['closed_net']})
                detail.append({'basket':g,'month':start,'arm':arm,'cost':tag,'n':len(rows),'net':result['net'],
                               'partial_cash_change':result['closed_net'],'unpriced':int(result['net'] is None),
                               'last_close_utc':stamp(rows[-1][3]) if rows else '','ledger_sha256':result['hash']})
            row={'start':start,'end':end,'values':values}
            assert row==worker['history'][seq],(g,arm,start)
            results[arm].append(row)
    assert max_last_exit<0
    stats.update(monthly_records=reviewed,closed_rows_including_cost_repeats=closed,
                 unresolved_rehearsal_records=unresolved,minimum_seconds_from_last_sale_to_boundary=-max_last_exit,
                 recorded_picks_including_no_action=len(feed)*len(results))
    return results,stats

