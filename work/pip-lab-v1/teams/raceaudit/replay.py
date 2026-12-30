"""Offline independent replay, using only Python 3.12 standard library."""
import itertools, hashlib, json, csv, struct
from pathlib import Path
from math import floor, fsum, sqrt
from collections import Counter
from datetime import datetime, UTC
D=Path(__file__).resolve().parent
L=D.parents[1]
R=L/'run01'
read=lambda p:json.loads(p.read_bytes())
hashbytes=lambda b:hashlib.sha256(b).hexdigest()
sha=lambda p:hashbytes(p.read_bytes())
canon=lambda x:(json.dumps(x,sort_keys=True,separators=(',',':'))+'\n').encode()
utc=lambda ym:int(datetime.fromisoformat(ym+'-01T00:00:00+00:00').timestamp())
labels='Momentum|Buy a dip|Breakout|Taker flow|Established assets|Unusual activity|Technical trend|Market sentiment|Mean reversion|Long hold|Adaptive mix|Quiet to active'.split('|')
lengths=[24,12,24,12,48,12,24,24,12,96,24,24]
costs=[['standard',20,3100],['stress',50,6200],['lower',10,310]]
phases=['explore','validation','later']
windows={'majors':['2024-08','2025-08','2026-02','2026-08'],'solana':['2025-01','2025-12','2026-06','2026-12']}
arms=range(1,13)
pin=sha(L/'protocol.json')
def proofs():
    p=read(L/'protocol.json')
    d=p['data']
    r=read(R/'receipt.json')
    assert pin==r['plan'] and p['at']*1e9 < r['start']
    assert [d[k] for k in ('arms','hours','start','periods','scenarios')]==[labels,lengths,8000000,windows,costs]
    assert d['spec']==sha(L/'Study.md') and d['mood']==sha(L/'teams/mood/daily.csv')
    assert len(d['rules'])==6 and set(d['sources'])==set(windows)
    for f,h in d['rules'].items():
        assert sha(L/'engine'/f)==h
    for group,files in d['sources'].items():
        assert set(files)=={'bin','jsonl','json'}
        for suffix,h in files.items():
            assert sha(L/'inputs'/(group+'.'+suffix))==h
    workers=r['records']
    assert sorted(x['worker'] for x in workers)==list(arms) and len({x['pid'] for x in workers})==12
    for x in workers:
        assert r['start']<=x['begin']<x['end']<=r['end']
        assert x['sha']==sha(R/('arm-%02d.json'%x['worker']))
    overlap=min(x['end'] for x in workers)-max(x['begin'] for x in workers)
    assert overlap>0 and r['parallel']==12 and sha(R/'outcomes.json')==r['digest']
    return {'plan_sha256':pin,'worker_hashes_verified':12,'worker_distinct_pids':12,'common_interval_ns':overlap,
            'run_total_ns':r['end']-r['start'],'scope':'Local wall clock logs overlap. They cannot prove simultaneous CPU use or independence.'}

def measure(hist):
    close=[x[3] for x in hist]
    if 0. in close: return None
    p=close[-1]
    increments=[b-a for a,b in itertools.pairwise(close[153:])]
    distance=sum(map(abs,increments))
    index=sum(t for t in increments if t>0)/distance if distance else .5
    avg=fsum(close[144:])/24
    sig=sqrt(fsum((v-avg)**2 for v in close[144:])/24)
    turn=[x[4] for x in hist]
    six=sum(turn[162:])
    ref=sum(turn[138:162])
    if not min(six,ref): return None
    direct=[p/close[j]-1 for j in (166,161,143,95,0)]
    return direct+[p/max(x[1] for x in hist[143:167])-1,4*six/ref,sum(x[6] for x in hist[162:])/six,
                   fsum(abs(x[3]/x[0]-1) for x in hist[120:144])/24,index,p/avg-1,(p-avg)/sig if sig else 0.,
                   (fsum(close[160:])/8)/avg-1,(fsum(close[159:167])/8)/(fsum(close[143:167])/24)-1,sum(turn[144:])]

def choose(values,mood):
    stacks=[[] for _ in arms]
    if len(values)>=4:
        breadth=sum(v[2]>0 for v in values.values())/len(values)
        for sym,v in sorted(values.items()):
            hour,six,day,three,week,new,vol,buy,quiet,index,_,z,trend,before,_=v
            major=sym in {'ETHUSDT','SOLUSDT','BNBUSDT','BTCUSDT','SOLUSDC'}
            up=six>0 and day>0
            rules=[
                (up,day),(week>0 and hour>0 and six<-.015,-six),(new>0 and vol>1.25,new),
                (buy>.54 and six>0 and vol>=1.2,buy),(major and week>0 and day>=0,week),
                (vol>=2 and .005<six<.1,vol),(trend>0 and before<=0 and .5<index<.8,trend),
                (hour>0 and day<0 and mood is not None and mood<=35,-day),
                (index<.4 and z<=-1.75,-z),(three>0 and week>0,week+three/2),
                ((breadth>=.6 and up) or (breadth<=.4 and index<.4 and z< -1.75),day if breadth>=.6 else -z),
                (new>0 and buy>.5 and vol>1.5 and quiet<.004,new/(quiet+.0001))]
            for stack,(ok,score) in zip(stacks,rules):
                if ok: stack.append((score,sym))
    return [[e[1] for e in sorted(stack,key=lambda e:-e[0])] for stack in stacks]

def load(group):
    info=read(L/'inputs'/(group+'.json'))
    data=struct.iter_unpack('<7d',(L/'inputs'/(group+'.bin')).read_bytes())
    tape={s:list(itertools.islice(data,info['hours'])) for s in info['symbols']}
    assert next(data,None) is None
    moods={int(d['t']):int(d['value']) for d in csv.DictReader((L/'teams/mood/daily.csv').read_text().splitlines())}
    signature=hashlib.sha256()
    feed=[]
    count=Counter()
    for step in range(168,info['hours'],6):
        t=info['start']+3600*step
        mood=moods.get((t//86400-1)*86400)
        raw={s:measure(series[step-168:step]) for s,series in tape.items()}
        signature.update(canon([step,mood,list(raw.values())]))
        eligible={s:f for s,f in raw.items() if f is not None}
        count[len(eligible)]+=1
        feed.append((step,choose(eligible,mood)))
    assert signature.hexdigest()==sha(L/'inputs'/(group+'.jsonl')),group
    return info['start'],tape,feed,{'feature_sha256':signature.hexdigest(),'feature_lines':len(feed),
                                  'eligible_per_review':dict(count),'rankings_sha256':hashbytes(canon(feed))}

def path(group,arm,phase,terms,base,tape,feed,omit=None,delay=1):
    index=phases.index(phase)
    left,right=windows[group][index:index+2]
    start,finish=[(utc(d)-base)//3600 for d in (left,right)]
    clock=lambda h:base+3600*h
    tag,bps,fee=terms
    mult=((10000-bps)/10000)**2
    gain=lambda amount,r:floor((amount*mult)*r)-amount-(fee+fee)
    sol=tape['SOLUSDT' if group=='majors' else 'SOLUSDC']
    hold=gain(620000,sol[finish-1][0]/sol[start+1][0])
    cash=peak=8000000
    draw=cost=free=0
    checks=Counter()
    records=[]
    dangling=None
    for step,ranked in feed:
        if step<start or step>=finish: continue
        checks['reviews']+=1
        sym=next((s for s in ranked[arm-1] if s!=omit),None)
        if not sym: continue
        checks['signals']+=1
        if step<free:
            checks['overlap']+=1
            continue
        entry=step+delay
        end=entry+lengths[arm-1]
        if end>=finish:
            checks['window_end']+=1
            continue
        size=min(62,(min(cash,8200000)//10-fee-fee)//10000)*10000
        if size<420000:
            checks['too_small']+=1
            continue
        assert size+2*fee<=min(cash//10,820000)
        market=tape[sym]
        buy=market[entry][0]
        if not buy:
            checks['no_entry']+=1
            continue
        limit=.85*buy
        for k in range(entry,end+1):
            opening,_,bottom,*_=market[k]
            if not opening:
                dangling={'decision':clock(step),'asset':sym,'entry':clock(entry),'unknown':clock(k),'size':size}
                checks['unpriced']+=1
                break
            if k==end:
                reason='time'
                factor=opening/buy
                break
            if bottom<=limit:
                reason='stop'
                factor=opening/buy if opening<limit else .85
                break
        if dangling: break
        checks[reason]+=1
        free=k+1
        amount=gain(size,factor)
        cash+=amount
        peak=max(peak,cash)
        draw=max(draw,peak-cash)
        cost+=floor(size*round(factor,12))-size-amount
        records.append([clock(step),sym,clock(entry),clock(k),reason,size,round(factor,12),amount,cash])
    pnl=[r[-2] for r in records]
    assert cash==8000000+sum(pnl)
    return {'group':group,'id':arm,'phase':phase,'start':left,'end':right,'scenario':tag,
            'bps':bps,'fee':fee,'n':len(records),'wins':sum(p>0 for p in pnl),'flat':pnl.count(0),
            'net':None if dangling else sum(pnl),'closed_net':sum(pnl),
            'without_best':sum(pnl)-max(pnl) if len(pnl)>1 else None,'draw':draw,'cost_total':cost,
            'hold_sol':hold,'audit':dict(checks),'unresolved':dangling,'trades':records}

def test(cases):
    results=[]
    for group,arm in itertools.product(windows,arms):
        v,l,s=[cases[group,arm,phase,tag] for phase,tag in [('validation','standard'),('later','standard'),('later','stress')]]
        criteria={
            '100_closed_each':min(v['n'],l['n'])>=100,
            'outcomes_known':all(x['net'] is not None for x in (v,l,s)),
            'positive_both':all(x['net'] is not None and x['net']>0 for x in (v,l)),
            'beats_sol_both':all(x['net'] is not None and x['net']>x['hold_sol'] for x in (v,l)),
            'positive_ex_best_both':all(x['net'] is not None and x['without_best'] is not None and x['without_best']>0 for x in (v,l)),
            'positive_stress_later':s['net'] is not None and s['net']>0}
        results.append({'group':group,'id':arm,'label':labels[arm-1],'passes':all(criteria.values()),'criteria':criteria,
                       'validation_n':v['n'],'later_n':l['n'],'validation_net':v['net'],'later_net':l['net'],
                       'validation_without_best':v['without_best'],'later_without_best':l['without_best'],'later_stress':s['net']})
    return results

def overlap(cases):
    result=[]
    for group,phase,tag in itertools.product(windows,phases,[t[0] for t in costs]):
        selected=[cases[group,arm,phase,tag] for arm in arms]
        lines=[r for case in selected for r in case['trades']]
        starts=Counter((r[1],r[2]) for r in lines)
        fills=Counter(tuple(r[:5]) for r in lines)
        result.append({'group':group,'phase':phase,'cost_case':tag,'closed_rows':len(lines),'distinct_symbol_entry':len(starts),
                       'repeated_symbol_entry_groups':sum(n>1 for n in starts.values()),'max_arms_same_entry':max(starts.values()),
                       'distinct_symbol_entry_exit_reason':len(fills),'unresolved_arms':[r['id'] for r in selected if r['unresolved']],
                       'positive_arms':[r['id'] for r in selected if r['net'] is not None and r['net']>0],
                       'beats_sol_arms':[r['id'] for r in selected if r['net'] is not None and r['net']>r['hold_sol']]})
    return result

def challenge(base,tape,feed):
    # All major hours are present. Omitting one symbol leaves six eligible.
    # Arm 10 scores do not depend on breadth so re-ranking is by next candidate.
    res={}
    for phase in phases:
        calc=lambda **kw:path('majors',10,phase,costs[0],base,tape,feed,**kw)
        primary=calc()
        best=max(primary['trades'],key=lambda r:r[-2])
        loo={}
        for symbol in tape:
            alt=calc(omit=symbol)
            loo[symbol]=[alt['n'],alt['net']]
        net=primary['net']
        res[phase]={'standard_net':net,'best_symbol':best[1],'best_entry_utc':datetime.fromtimestamp(best[2],UTC).isoformat(),
                    'best_pnl':best[-2],'standard_without_best':primary['without_best'],
                    'two_best_removed_no_reinvestment':net-sum(sorted((r[-2] for r in primary['trades']),reverse=True)[:2]),
                    'remove_realized_zec_no_reinvestment':net-sum(r[-2] for r in primary['trades'] if r[1]=='ZECUSDT'),
                    'reselect_excluding_each_symbol_n_and_net':loo,'delay_entry_two_hours_net':calc(delay=2)['net']}
    return res

def main():
    report={'scope':'Independent offline reconstruction, no imports from the scoring engine. Monetary amounts in integer microdollars. UTC and end-exclusive windows.',
            'hash_and_timing':proofs(),'features':{},'worker_replay_sha256':{}}
    books={a:{} for a in arms}
    cases={}
    for name in windows:
        base,tape,feed,stats=load(name)
        report['features'][name]=stats
        for arm in arms:
            outputs=[path(name,arm,phase,terms,base,tape,feed) for phase in phases for terms in costs]
            for x in outputs:
                cases[name,arm,x['phase'],x['scenario']]=x
            books[arm][name]={'id':arm,'label':labels[arm-1],'duration':lengths[arm-1],'outcomes':outputs}
        if name=='majors':
            report['posthoc_major_long_hold_challenge']=challenge(base,tape,feed)
        del tape,feed
    summaries=[]
    for arm in arms:
        file=R/('arm-%02d.json'%arm)
        obj={'plan':pin,'arm':arm,'books':books[arm]}
        if file.read_bytes()!=canon(obj):
            original=read(file)
            for name in windows:
                for a,b in zip(books[arm][name]['outcomes'],original['books'][name]['outcomes']):
                    if a!=b:
                        raise AssertionError((arm,name,a['phase'],a['scenario'],[k for k in a if a[k]!=b[k]]))
            raise AssertionError('Serialization differed for '+file.name)
        report['worker_replay_sha256'][file.name]=hashbytes(canon(obj))
        for name in windows:
            for out in books[arm][name]['outcomes']:
                summaries.append({k:v for k,v in out.items() if k!='trades'})
    assert len(cases)==len(summaries)==216 and canon(summaries)==(R/'outcomes.json').read_bytes()
    report['path_count']=len(cases)
    report['byte_identical_arm_files']=len(books)
    report['identical_outcomes_sha256']=hashbytes(canon(summaries))
    report['closed_ledger_rows_including_repetitions']=sum(v['n'] for v in summaries)
    report['unresolved_cases']=sum(v['net'] is None for v in summaries)
    report['completed_cases']=sum(v['net'] is not None for v in summaries)
    report['cohort_and_overlap']=overlap(cases)
    report['filters_by_arm_and_group']=test(cases)
    report['passes']=[(x['group'],x['id']) for x in report['filters_by_arm_and_group'] if x['passes']]
    report['caveat']='Time exits alone cannot reach 100 trades for the 48 h and 96 h arms under the one-position rule in these six-month windows. Early stops can shorten occupancy.'
    report['source_receipt']=read(D/'sources.json')
    for rel in ('chronology/receipt.json','fees/receipt.json'):
        report.setdefault('specialist_receipt_hashes',{})[rel]=sha(D/rel)
    (D/'receipt.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print('Matched',len(summaries),'cases and',report['closed_ledger_rows_including_repetitions'],'ledger rows. Gate passes',report['passes'])
    print('Overlap',report['hash_and_timing']['common_interval_ns'])
    print('Challenge',report['posthoc_major_long_hold_challenge'])
    print('Later', [x for x in report['cohort_and_overlap'] if x['phase']=='later' and x['cost_case']=='standard'])
if __name__=='__main__':
    main()

