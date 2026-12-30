"""Reconcile PIP-366 against the recorded daily cases. Default run is read-only."""
from pathlib import Path
import subprocess
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from trace import (HERE, ROOT, OWNERS, FEEDS, FEES, HOURS, PINS, D, Counter, defaultdict,
                   amount, broad, classification, csv, data, digest, events, key, need, packed,
                   run_path, table, totals)


def synthetic():
    row = dict(decision='03',entry='04',symbol='SOL')
    prior = dict(decision='02',exit='03',pair='unshared',root='01',depth='1')
    for symbol,status,cause,root,depth in [
            ('','blank','nomination','03',0), ('SOL','busy','occupancy','01',2),
            ('SOL','close','size','03',0), ('SOL','open','execution_price','03',0),
            ('SOL','late','horizon','03',0), ('SOL','cash','cash','03',0)]:
        active = prior if status in ('blank','busy') else None
        result = classification(row,dict(status=status,symbol=symbol),active,None)
        need(result==(cause,root,depth),'synthetic cause')
    for status,active in [('busy',None),('busy',dict(prior,exit='02')),('missing',None)]:
        try:
            classification(row,dict(status=status,symbol='SOL'),active,None)
        except ValueError:
            continue
        raise ValueError('accepted missing or stale blocker')


def read(name):
    return list(csv.DictReader(data('robustness/'+name).decode('utf-8-sig').splitlines()))


def group(rows,checks):
    old = {(r['feed'],r['micro'],r['hour']):r for r in read('round37/Summary.csv')
           if r['window']=='restart' and r['group']=='all'}
    cross = {(r['signal'],r['micro']):r for r in read('round27/Comparison.csv')
             if r['window']=='restart' and r['mode']=='daily'}
    results = []
    for feed in FEEDS:
        for micro in FEES:
            cid = feed+'|'+micro
            buys = [r for r in rows if r['signal']==feed and r['micro']==micro]
            critic,overlap,other,gate = (checks[k][cid] for k in
                                         ('critic','breadth','median_day','extension'))
            need(critic['n']==overlap['n']==len(buys)==other['shared']==35 and
                 critic['shared']==overlap['shared']==27 and
                 critic['unshared']==overlap['unshared']==8,'coverage')
            need(other['matched_only']==other['crossed_only']==other['changed_status']==0 and
                 D(other['crossed_minus_matched_net'])==(1 if feed=='kucoin' else -1)*
                 D(cross[feed,micro]['total_delta']), 'changed crossed ledger')
            need(gate['unresolved']==gate['missing']==0 and D(gate['min_cap'])==D('.62') and
                 D(gate['min_cash'])>=D('6.20') and sum(gate['reason_counts'].values())==488,
                 'size or data')
            need({r['root'] for r in buys if r['pair']=='unshared'} and
                 len({r['root'] for r in buys if r['pair']=='unshared'})==critic['roots'],'root mismatch')
            for label in ('all','shared','unshared','nomination','occupancy'):
                parts = [r for r in buys if label in ('all',r['pair'],r['cause'])]
                n = len(parts)
                sums = totals(parts)
                pct = sum((D(r['o1'])/D(r['c1'])-1)*100 for r in parts)/n
                result = dict(feed=feed,micro=micro,group=label,n=n,wait_pct=str(pct),**sums)
                if label=='unshared':
                    need(all(D(sums[k])==D(critic[k]) for k in ('wait','gross1','net24')),
                         'independent arithmetic')
                if label in ('all','shared','unshared'):
                    hset = checks['horizons'][cid][label]
                    fee = checks['concentration'][feed][label]
                    need(fee['common']==fee['repeated_context']==hset['n']==n and
                         D(fee['fixed'])==D('-.0004')*n and D(hset['wait'])==D(sums['wait']) and
                         abs(D(str(hset['wait_pct']))-pct)<D('1e-12'), 'time or fee discrepancy')
                for h in HOURS:
                    mark_pct = sum((D(r['marks'][h]['raw_exit'])/D(r['o1'])-1)*100 for r in parts)/n
                    result['pct'+str(h)] = str(mark_pct)
                    if label in ('all','shared','unshared'):
                        mark = hset['marks'][str(h)]
                        need(abs(D(str(mark['raw_pct']))-mark_pct)<D('1e-12') and
                             all(D(mark[k])==D(sums[k+str(h)]) for k in ('gross','net','cost')),
                             'holder mismatch')
                    ref = old[feed,micro,str(h)]
                    if label=='all':
                        need(D(sums['wait'])==D(ref['delay']) and all(
                            D(sums[k+str(h)])==D(ref[k]) for k in ('gross','net','cost')), 'prior timing')
                    if label=='shared':
                        need(D(ref['shared'])==n and abs(pct-D(ref['shared_delay_pct']))<D('1e-34')
                             and abs(mark_pct-D(ref['shared_hold_pct']))<D('1e-34'), 'matched prior means')
                results.append(result)
    return results


def verify_removal(left,evidence):
    all_marks = totals(left,True)
    for k in ('wait','gross1','net24'):
        other = k if k in evidence else 'first'
        need(D(all_marks[k])==D(evidence[other]),'deletion arithmetic')


def sensitivity(rows,checks):
    omissions,annotations = [],{}
    for fee in FEES:
        part = [r for r in rows if r['micro']==fee]
        unshared = [r for r in part if r['pair']=='unshared']
        by_root = defaultdict(list)
        for r in unshared:
            by_root[r['root']].append(r)
        connected = broad(part)
        challenge = checks['drawdown'][fee]
        need({k:{key(r) for r in v} for k,v in connected.items()}==
             {c['root']:{(r['feed'],r['decision']) for r in c['members']} for c in challenge['components']},
             'link reconstruction')
        for root,rs in connected.items():
            for r in rs:
                annotations[fee,key(r)]=root
        labels = checks['omit_jump'][fee]
        need(set(by_root)==set(labels['removed']) and
             len(connected)==challenge['n_components'],'chain coverage')
        test = checks['peer_drop'][fee]
        baseline = totals(part,True)
        omissions.append(dict(micro=fee,kind='baseline',excluded='',removed_k=0,removed_b=0,**baseline))
        for method,sets in [('nomination_first',by_root),('linked',connected),('coin',{
              s:[r for r in unshared if r['symbol']==s] for s in sorted({r['symbol'] for r in unshared})}),
              ('month',{s:[r for r in unshared if r['decision'][:7]==s]
                        for s in sorted({r['decision'][:7] for r in unshared})})]:
            for root,members in sets.items():
                ids = {key(r) for r in members}
                left = [r for r in part if key(r) not in ids]
                remaining = [r for r in left if r['pair']=='unshared']
                removed = Counter(r['signal'] for r in members)
                if method=='nomination_first':
                    independent = labels['removed'][root]
                    need(independent['count']==len(members),'chain size')
                    verify_removal(left,independent['all'])
                    verify_removal(remaining,independent['unmatched'])
                elif method in ('coin','month'):
                    independent = test['by_'+method][root]
                    verify_removal(left,independent['whole'])
                    verify_removal(remaining,independent['unshared'])
                residue = totals(left,True)
                contribution = totals(members,True)
                need(all(D(residue[k])+D(contribution[k])==D(baseline[k]) for k in baseline),
                     'removed wrong records')
                omissions.append(dict(micro=fee,kind=method,excluded=root,removed_k=removed['kucoin'],
                                      removed_b=removed['binance'],**residue))
    return omissions,annotations


def outputs(rows,checks):
    parts = group(rows,checks)
    omissions,annotations = sensitivity(rows,checks)
    events, details = {},[]
    for r in rows:
        if r['pair']=='unshared':
            event = {k:r[k] for k in ('signal','decision','symbol','entry','exit','other_pick',
                     'other_status','active_decision','active_symbol','active_exit','cause','root','depth')}
            event['linked_root'] = annotations[r['micro'],key(r)]
            need(events.setdefault(key(r),event)==event,'changed fee context')
        details.append(dict(feed=r['signal'],micro=r['micro'],decision=r['decision'],symbol=r['symbol'],
                            pair=r['pair'],cause=r['cause'],units=r['units'],c1=r['c1'],o1=r['o1'],
                            **amount(r)))
    need(len(events)==16 and len(details)==140 and len(parts)==20,'record count')
    result = {'Events.csv':table(list(events.values())),'Contributions.csv':table(details),
              'Groups.csv':table(parts),'Omissions.csv':table(omissions)}
    programs = ['trace.py','test.py','API.md']+[n+'/'+f for n in OWNERS for f in ('module.py','test.py')]
    checks['receipt'] = dict(inputs=PINS,programs={p:digest((HERE/p).read_bytes()) for p in programs},
                             tables={k:digest(v) for k,v in result.items()},
                             fee_records=len(rows),event_count=len(events),fresh=0)
    result['Checks.json']=packed(checks)
    return result


def main():
    need(sys.argv[1:] in ([],['seal']), 'normal run without arguments')
    synthetic()
    for name in OWNERS:
        subprocess.run([sys.executable,'-B','-I','-S','test.py'],cwd=HERE/name,
                       timeout=60,check=True,capture_output=True)
    rows = events()
    fixed = digest(packed(rows))
    checks = {}
    for name in OWNERS:
        checks[name] = run_path(str(HERE/name/'module.py'))['analyze'](rows)
        need(digest(packed(rows))==fixed,'changed input records')
    result = outputs(rows,checks)
    for name,blob in result.items():
        path = HERE/name
        if sys.argv[1:]:
            with path.open('xb') as handle:
                handle.write(blob)
        need(path.read_bytes()==blob,'changed result '+name)
        print(name,digest(blob))
    print('PASS 9 suites, 4 daily cases, 140 fee records, 16 unshared events, no new sales')


if __name__=='__main__':
    main()

