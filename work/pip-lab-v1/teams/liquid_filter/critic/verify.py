"""Independent PIP-142 reconstruction, standard library only. No imports from either study."""
import sys, json, hashlib, math, datetime
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
DIGESTS = {
    'teams/liquid_filter/Plan.md':'a4c8b72f6262065573887816415936b88a8c00933dfe2db7e19e202bd4ca1961',
    'protocol.json':'a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0',
    'run01/receipt.json':'d5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e',
    'run01/arm-06.json':'af0d6ef2fb3b44708ea1e460f6bfd00bd37c042aa7efbd71dae4703ade9990c4',
}
START = 8_000_000
SCENARIOS = {'standard':(20,3100), 'stress':(50,6200)}
sha = lambda data: hashlib.sha256(data).hexdigest()

def load(rel):
    block = (LAB/rel).read_bytes()
    assert sha(block) == DIGESTS[rel], rel
    return json.loads(block) if rel.endswith('.json') else block

def settlement(amount, ratio, scenario):
    bp, fee = SCENARIOS[scenario]
    return math.floor(amount * ((10000-bp) / 10000) ** 2 * ratio) - 2*fee - amount

def rank(names, day, bars):
    measures = {}
    for name in names:
        section = bars[name][day - 360:day]
        if len(section) != 360 or not all(row[6] for row in section):
            return None
        daily = [(section[k-1][3], math.fsum(x[4] for x in section[k-24:k])) for k in range(24,361,24)]
        measures[name] = math.fsum(abs(b[0]/a[0]-1)/b[1] for a,b in zip(daily,daily[1:])) / 14
    return sorted(names, key=lambda name: (measures[name],name))

def disposition(hour, rows):
    entry = rows[hour+1][0]
    if entry == 0:
        return 'no_entry', hour+1, None
    for k in range(hour+1,hour+14):
        op,_,lo = rows[k][:3]
        if op == 0:
            return 'unpriced', k, None
        if k == hour + 13:
            return 'time', k, op / entry
        if lo <= entry * .85:
            return 'stop', k, min(.85, op / entry)

def evaluate(rows, unknown=(), unpriced=()):
    profits = [x['net'] for x in rows]
    peak = worst = total = 0
    by_asset = Counter()
    costs = nominal = hours = fixed = 0
    bad = []
    for x in rows:
        size = x['size']
        if not (420000<=size<=620000 and size%10000==0 and size+2*x['fee']<=min(820000,(START+total)//10)):
            bad.append(x['attempt'])
        nominal += size
        hours += x['exit']-x['entry']
        total += x['net']
        peak = max(peak,total)
        worst = max(worst,peak-total)
        by_asset[x['symbol']] += x['net']
        costs += math.floor(size*x['ratio'])-size-x['net']
        fixed += 2*x['fee']
    best_name = sorted(by_asset,key=lambda k: (-by_asset[k],k))[0] if by_asset else None
    missing = sorted(set(unknown)|set(unpriced)|set(bad))
    return dict(closed=len(rows), wins=sum(p>0 for p in profits), nominal=nominal, exposure_hours=hours,
                net=total if not missing else None, known=total, cost=costs, fixed=fixed, draw=worst,
                without_best_trade=total-max(profits) if profits else None, best_asset=best_name,
                without_best_asset=total-by_asset[best_name] if best_name else None, by_asset=dict(by_asset),
                missing=missing, failed_budget=bad, unresolved=list(unpriced))

def read_series(group,proto):
    for suffix, h in proto['sources'][group].items():
        DIGESTS['inputs/'+group+'.'+suffix]=h
    path='inputs/'+group+'.'
    desc=load(path+'json')
    symbols=desc['symbols']
    n=desc['hours']
    assert desc['start']%86400==0 and desc['end']==desc['start']+3600*n
    assert desc['sha']==DIGESTS[path+'bin'] and symbols==sorted(set(symbols)) and len(symbols)==7
    data=memoryview(load(path+'bin')).cast('d')
    assert len(data)==n*49
    bars={}
    for j,name in enumerate(symbols):
        history=[]
        for k in range(7*n*j,7*n*(j+1),7):
            row=tuple(data[k:k+6])
            valid=all(x>0 and math.isfinite(x) for x in row)
            assert valid or all(x==0 for x in row)
            history.append(row+(valid,))
        bars[name]=history
    decisions={}
    for z,line in enumerate(load(path+'jsonl').splitlines()):
        hour,_,fields=json.loads(line)
        assert hour==168+6*z and len(fields)==7
        if hour < utc_index(proto['periods'][group][1], desc['start']):
            continue
        candidates=[]
        eligible=[]
        for name, feat in zip(symbols,fields):
            hist=bars[name][hour-168:hour]
            if any(row[3]<=0 for row in hist):
                assert feat is None
                continue
            ret=hist[-1][3]/hist[-7][3]-1
            multiple=4*sum(row[4] for row in hist[-6:])/sum(row[4] for row in hist[-30:-6])
            assert (ret,multiple)==(feat[1],feat[6])
            eligible.append(name)
            if .005<ret<.10 and multiple>=2:
                candidates.append((-multiple,name))
        decisions[hour]=(min(candidates)[1] if len(eligible)>=4 and candidates else None,eligible)
    assert z+1==len(range(168,n,6))
    return desc['start'],bars,decisions

def utc_index(month, t0):
    y,m=map(int,month.split('-'))
    return (int(datetime.datetime(y,m,1,tzinfo=datetime.UTC).timestamp())-t0)//3600

def reconstruct(v,bars,decisions,t0):
    left,right=[utc_index(v[k],t0) for k in ('start','end')]
    tag=v['scenario']
    bp,fee=SCENARIOS[tag]
    assert (bp,fee)==(v['bps'],v['fee'])
    mark=lambda i:t0+3600*i
    settled=START
    busy=-1
    counts=Counter()
    attempts=[]
    trades=[]
    unresolved=None
    for hour in range(left,right,6):
        counts['reviews']+=1
        name,_=decisions[hour]
        if name is None:
            continue
        counts['signals']+=1
        if hour<=busy:
            counts['overlap']+=1
            continue
        if hour+13>=right:
            counts['window_end']+=1
            continue
        size=next((x for x in range(620000,419999,-10000) if x+fee*2<=820000 and 10*(x+fee*2)<=settled),None)
        if size is None:
            counts['too_small']+=1
            continue
        reason,sale,ratio=disposition(hour,bars[name])
        counts[reason]+=1
        record=dict(decision=hour,symbol=name,entry=hour+1,exit=sale,reason=reason,size=size,ratio=ratio,
                    fee=fee,attempt=len(attempts)+1)
        attempts.append(record)
        if reason=='no_entry':
            continue
        if reason=='unpriced':
            unresolved=dict(decision=mark(hour),asset=name,entry=mark(hour+1),unknown=mark(sale),size=size)
            break
        assert all(row[6] for row in bars[name][hour+1:sale+1])
        change=record['net']=settlement(size,ratio,tag)
        settled+=change
        trades.append([mark(hour),name,mark(hour+1),mark(sale),reason,size,round(ratio,12),change,settled])
        busy=sale
    assert trades==v['trades'] and dict(counts)==v['audit'] and unresolved==v['unresolved']
    stats=evaluate([a for a in attempts if 'net' in a])
    assert (stats['known'],stats['closed'],stats['wins'],stats['draw'],stats['without_best_trade'])==(
        v['closed_net'],v['n'],v['wins'],v['draw'],v['without_best'])
    assert not stats['failed_budget'] and stats['known']==v['net'] and unresolved is None
    assert sum(math.floor(t[5]*t[6])-t[5]-t[7] for t in trades)==v['cost_total']
    stats['display_ratio_cost']=v['cost_total']
    stats['attempts']=len(attempts)
    stats['audit']=dict(counts)
    sol=next(k for k in bars if k.startswith('SOLUS'))
    missing=[mark(i) for i in range(left+1,right) if not bars[sol][i][6]]
    assert not missing
    rel=bars[sol][right-1][0]/bars[sol][left+1][0]
    hold=settlement(620000,rel,tag)
    assert hold==v['hold_sol']
    stats['hold_sol']=hold
    stats['hold_cost']=math.floor(620000*rel)-620000-hold
    stats['hold_hours_checked']=right-left-1
    stats['hold_gaps']=missing
    return attempts,stats

def compare(book,period,data):
    t0,bars,decisions=data
    archive={x['scenario']:x for x in book['outcomes'] if x['phase']==period and x['scenario'] in SCENARIOS}
    originals={}
    attempts={}
    for tag in SCENARIOS:
        attempts[tag],originals[tag]=reconstruct(archive[tag],bars,decisions,t0)
    standard,stress=attempts.values()
    assert len(standard)==len(stress)
    sol=bars[next(k for k in bars if k.startswith('SOLUS'))]
    audit=[]
    mismatch=[]
    unknown=[]
    regimes={}
    for a,b in zip(standard,stress):
        num,i=a['attempt'],a['decision']
        conflicts=[key for key in ('attempt','decision','symbol','entry','exit','reason','ratio','size') if a[key]!=b[key]]
        if conflicts:
            assert conflicts==['size']
            mismatch.append(num)
        assert decisions[i][0]==a['symbol']
        names=decisions[i][1]
        day=i//24*24
        ordering=rank(names,day,bars)
        cutoff=max(1,3*len(names)//10)
        rank_no=ordering.index(a['symbol'])+1 if ordering else None
        if not rank_no:
            unknown.append(num)
        regime='unknown'
        if day>=721 and all(row[6] for row in sol[day-721:day]):
            difference=sol[day-1][3]-sol[day-721][3]
            regime='rising' if difference>0 else 'falling' if difference<0 else 'flat'
        regimes[num]=regime
        audit.append(dict(num=num,ts=t0+i*3600,symbol=a['symbol'],eligible=len(names),rank=rank_no,cutoff=cutoff,
                          admitted=None if rank_no is None else rank_no<=cutoff,regime=regime,
                          size=a['size'],stress_size=b['size'],stress_conflicts=conflicts))
    paths={}
    for label,selected in {'all':[x['num'] for x in audit], 'third':[x['num'] for x in audit if x['num']%3==0],
                           'filtered':[x['num'] for x in audit if x['admitted']]}.items():
        paths[label]={}
        for tag in SCENARIOS:
            miss=[i for i in selected if tag=='stress' and i in mismatch]
            sample=[attempts[tag][i-1] for i in selected if i not in miss]
            subset=[r for r in sample if 'net' in r]
            unresolved=[r['attempt'] for r in sample if r['reason']=='unpriced']
            stats=evaluate(subset,miss+(unknown if label=='filtered' else []),unresolved)
            stats['selected']=len(selected)
            stats['matched']=len(sample)
            stats['no_entry']=sum(x['reason']=='no_entry' for x in sample)
            if label=='filtered' and tag=='standard':
                stats['regimes']={key:evaluate([r for r in subset if regimes[r['attempt']]==key])
                                  for key in ['rising','falling','flat','unknown']}
            paths[label][tag]=stats
    s=paths['filtered']['standard']
    f=paths['filtered']['stress']
    gates=dict(activity=s['closed']>=100, rank_complete=not unknown, identical_schedule=not mismatch,
               filtered_stress_coverage=not f['missing'], all_comparisons=all(x['net'] is not None for z in paths.values() for x in z.values()),
               affordable=all(not x['failed_budget'] for z in paths.values() for x in z.values()),
               resolved=all(not x['unresolved'] for z in paths.values() for x in z.values()),
               beats_cash=s['net'] is not None and s['net']>0,
               beats_original=s['net'] is not None and s['net']>originals['standard']['net'],
               beats_third=s['net'] is not None and s['net']>paths['third']['standard']['net'],
               beats_hold=s['net'] is not None and s['net']>originals['standard']['hold_sol'],
               positive_stress=None if f['net'] is None else f['net']>0,
               excluding_best=s['without_best_trade']>0 if s['net'] is not None and s['closed'] else None)
    return dict(archive=originals,paths=paths,gates=gates,passes=all(gates.values()),rank_unknown=unknown,
                stress_mismatch=mismatch,selection=audit)

def replay():
    assert sys.version_info[:2]==(3,12) and sys.byteorder=='little' and __debug__
    load('teams/liquid_filter/Plan.md')
    protocol=load('protocol.json')['data']
    receipt=load('run01/receipt.json')
    sixth=load('run01/arm-06.json')
    assert receipt['plan']==sixth['plan']==DIGESTS['protocol.json']
    assert [x['sha'] for x in receipt['records'] if x['worker']==6]==[DIGESTS['run01/arm-06.json']]
    assert sixth['arm']==6 and protocol['start']==START
    assert protocol['scenarios'][:2]==[[key,*value] for key,value in SCENARIOS.items()]
    result={}
    for group in ('majors','solana'):
        book=sixth['books'][group]
        assert book['duration']==protocol['hours'][5]==12 and book['label']==protocol['arms'][5]=='Unusual activity'
        inputs=read_series(group,protocol)
        for number,period in enumerate(('validation','later'),1):
            for v in book['outcomes']:
                if v['phase']==period and v['scenario'] in SCENARIOS:
                    assert [v['start'],v['end']]==protocol['periods'][group][number:number+2]
            details=compare(book,period,inputs)
            result[group+' '+period]=details
            print(group,period, 'missing rank, stress', details['rank_unknown'], details['stress_mismatch'])
            for key,panel in details['paths'].items():
                print(key,[(s['closed'],s['net'],s['known'],s['cost'],s['missing']) for s in panel.values()])
            print('hold', [stats['hold_sol'] for stats in details['archive'].values()],details['gates'])
    return {'inputs':DIGESTS,'checker':sha(Path(__file__).read_bytes()),'windows':result}

if __name__=='__main__':
    blob=(json.dumps(replay(),sort_keys=True,indent=2)+'\n').encode('ascii')
    target=HERE/'Independent.json'
    if sys.argv[1:]==['--record']:
        with target.open('xb') as out:
            out.write(blob)
    elif sys.argv[1:]==['--check']:
        assert target.read_bytes()==blob
    print('receipt sha256',sha(blob))
