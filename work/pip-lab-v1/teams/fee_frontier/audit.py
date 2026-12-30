"""Compare PIP-58 against PIP-48, preserve every scenario and emit a deterministic receipt."""
from collections import Counter
import csv, gzip, io, json, sys
from seal import HOME,PRIOR,BASE,RATES,NAMES,SETUP,PERIODS,canonical,sha,code,once,check,when,signature,locked
from replay import Market,Window,account,interval_proof,utc,SEED
from test_replay import tests

def prior_csv(name):
    with (PRIOR/(name+'.csv')).open(encoding='ascii',newline='') as stream:
        yield from csv.DictReader(stream)

def as_csv(rows):
    target=io.StringIO(newline='')
    writer=csv.DictWriter(target,fieldnames=list(rows[0]),lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return target.getvalue().encode('ascii')

def sampling(matrix):
    table=[]
    for group in NAMES:
        for window in PERIODS:
            for setup in SETUP:
                for rate in RATES:
                    key=group,window,setup,*rate
                    v=matrix[key+('',)]
                    exclusions={sym:matrix[key+(sym,)]['net'] for sym in NAMES[group]}
                    def above(a,b=0):
                        return None if a is None or b is None else a>b
                    tests={'cash':above(v['net']),'btc':above(v['net'],v['hold_btc']),
                           'first':above(v['net'],v['hold_first']),
                           'sale':above(v['without_sale']),'month':above(v['without_month']),'asset':above(v['without_asset']),
                           'reranked':None if None in exclusions.values() else all(above(n) for n in exclusions.values())}
                    viable=all(tests.values()) and (window!='full' or v['sales']>=100)
                    worst=min((n,s) for s,n in exclusions.items() if n is not None) if None not in exclusions.values() else (None,'')
                    table.append(v|dict(exclusions_known=sum(x is not None for x in exclusions.values()),
                                     positive_exclusions=sum(bool(above(n)) for n in exclusions.values()),
                                     worst_exclusion=worst[1],worst_exclusion_net=worst[0],
                                     **{'test_'+k:b for k,b in tests.items()},conditions_met=viable))
    return table

def integrity(markets,rows):
    signals=0
    for r in prior_csv('signals'):
        market=markets[r['group']]
        i=(int(r['decision'])-utc(0))//3600
        active,ranked=market.reviews[i]
        leader=ranked[0] if len(active)>=4 and ranked else ''
        check((int(r['decision']),r['eligible'],r['ranked'],r['leader'])==
              (utc(i),'|'.join(active),'|'.join(ranked),leader),'prior signal')
        signals+=1
    check(signals==sum(len(m.reviews) for m in markets.values()),'decision inventory')
    def key(r): return r['group'],r['window'],'existing',*BASE[r['scenario']],r.get('omitted','')
    base_events={}
    sale_rows=0
    for r in prior_csv('trades'):
        if r['rule']!='renew': continue
        k=key(r)
        line=','.join(r[j] for j in ('symbol','entry','exit','stake','net','cash'))+'\n'
        base_events.setdefault(k,hashlib.sha256()).update(line.encode('ascii'))
        sale_rows+=1
    originals=0
    for r in prior_csv('cases'):
        if r['rule']!='renew': continue
        k=key(r)
        v=rows[k]
        for field in ('sales','extensions','stops','too_small','missed_entry','raw','friction','net','cash','draw',
                      'without_sale','without_month','without_asset','paid','received','busy','too_late'):
            value=v['late' if field=='too_late' else field]
            check((str(value) if value is not None else '')==r[field],f'prior {k} {field}')
        check(v['sale_digest']==base_events[k].hexdigest(),'original sale digest')
        originals+=1
    passive=0
    for r in prior_csv('passive'):
        q=rows[key(r)]
        check(q['hold_'+r['reference']]==(int(r['net']) if r['net'] else None),'prior passive')
        passive+=1
    check((originals,passive)==(192,48),'verification coverage')
    return dict(signals=signals,renewal_accounts=originals,sales=sale_rows,single_holds=passive)

def report(rows):
    groups={}
    for group in NAMES:
        for setup in SETUP:
            select=[v for v in rows if v['group']==group and v['setup']==setup]
            lookup={(v['window'],v['bp'],v['flat'],v['sale_bp']):v for v in select}
            full=[v for v in select if v['window']=='full']
            priced=[v for v in full if v['net'] is not None and v['bp']>0 and v['flat']>0]
            best=min(priced,key=lambda v:(-v['net'],v['bp'],v['flat'],v['sale_bp'])) if priced else {}
            positive=lambda v:v['net'] is not None and v['net']>0
            cash_windows=joint_windows=all_gates=0
            for rate in RATES:
                triple=[lookup[(period,*rate)] for period in PERIODS]
                cash_windows+=all(positive(x) for x in triple)
                joint_windows+=all(positive(x) and x['test_btc'] and x['test_first'] for x in triple)
                all_gates+=all(x['conditions_met'] for x in triple)
            selected=(best['bp'],best['flat'],best['sale_bp']) if best else None
            groups[group+'_'+setup]=dict(full_gain=sum(positive(v) for v in full),
                        full_gain_both_components=sum(positive(v) for v in priced),
                        full_beats_cash_and_holds=sum(positive(v) and bool(v['test_btc']) and bool(v['test_first']) for v in full),
                        all_windows_cash=cash_windows,all_windows_cash_and_holds=joint_windows,
                        all_conditions_all_windows=all_gates,best_rate=selected,
                        best_by_window={t:lookup[t,*selected]['net'] for t in PERIODS} if selected else None)
    return groups

def calculate():
    lock=code()
    check(canonical(tests())==(HOME/'Synthetic.json').read_bytes(),'synthetic verification')
    markets={group:Market(group) for group in NAMES}
    matrix={}
    intervals=[]
    bounds=[]
    stream=io.BytesIO()
    keys=['group','window','setup','bp','flat','sale_bp','omitted']
    header=keys+['symbol','decision','entry','exit','reason','extensions','stake','prior_cash','paid','received','raw','friction','deposit','net','cash']
    with gzip.GzipFile(mode='wb',fileobj=stream,mtime=0,compresslevel=5) as zipped:
        def emit(row):
            zipped.write((','.join(map(str,row))+'\n').encode('ascii'))
        emit(header)
        for g,m in markets.items():
            for window in PERIODS:
                for omit in ('',*m.names):
                    w=Window(m,markets['upper'].tape['BTCUSDT'],window,omit)
                    for setup in SETUP:
                        for rate in RATES:
                            k=g,window,setup,*rate,omit
                            def record(event):
                                check(list(event)==header[len(keys):],'event order')
                                emit((*k,*event.values()))
                            v=account(w,rate,setup,record)
                            check(k not in matrix and tuple(v[x] for x in keys)==k,'identity')
                            matrix[k]=v
                        if g=='next' and not omit:
                            for bp in (0,5,10,20):
                                proofs,details=interval_proof(w,setup,bp)
                                intervals.extend(proofs)
                                bounds.append(details)
    check(len(matrix)==2496 and len(bounds)==24,'complete matrix')
    earlier=integrity(markets,matrix)
    primary=sampling(matrix)
    check(len(primary)==312,'unmodified enrollment')
    counts=dict(accounts=len(matrix),original_roster=len(primary),sale_rows=sum(v['sales'] for v in matrix.values()),
                reduced_tickets=sum(v['reduced'] for v in matrix.values()),accounts_resized=sum(v['reduced']>0 for v in matrix.values()),
                missing_active=sum(v['net'] is None for v in matrix.values()),
                missing_passive=sum(v[k] is None for v in matrix.values() for k in ('hold_btc','hold_first')),
                segments=len(intervals),turning_points=sum(len(v['checks']) for v in bounds))
    decision=report(primary)
    summary=dict(counts=counts,groups=decision,original_matched=earlier,scope='historical sensitivity only',
                 independent_new_observations=0,eligible_for_execution=False,code=lock)
    check(code()==lock,'changed before write')
    return summary,{'Cases.csv':as_csv(list(matrix.values())),'Primary.csv':as_csv(primary),'Sales.csv.gz':stream.getvalue(),
                    'Intervals.csv':as_csv(intervals),'Bounds.json':canonical(bounds),'Summary.json':canonical(summary)}

def main(mode):
    check(mode in ('score','verify'),'mode')
    create=mode=='score'
    check(create != (HOME/'Receipt.json').exists(),'receipt mode')
    summary,artifacts=calculate()
    if not create: check(all((HOME/f).is_file() for f in artifacts),'required outputs')
    checksums={name:once(name,blob) for name,blob in artifacts.items()}
    receipt=locked('Receipt.json',dict(code=summary['code'],files=checksums),create)
    print(canonical(summary).decode(),receipt)

if __name__=='__main__':
    import hashlib
    main(sys.argv[1])
