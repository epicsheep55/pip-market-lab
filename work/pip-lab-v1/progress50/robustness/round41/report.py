"""Reconcile the 64 fixed cells, the two disjoint-day subsets and the exclusions."""
from runpy import run_path
from phase import (HERE, OWNERS, CASES, PIN, SCOPE, NAMES, D, F, H, START, StringIO, csv,
                   datetime, median, need, digest, packed, inputs, collect, reconcile, stats, money, average)


def text(x):
    if x is None:
        return ''
    v = F(x)
    return format(D(v.numerator)/D(v.denominator),'.15f')


def table(rows):
    s = StringIO(newline='')
    w = csv.DictWriter(s,tuple(rows[0]),lineterminator='\n')
    w.writeheader()
    w.writerows(rows)
    return s.getvalue().encode('ascii')


def eq(a,b,fields=('n','picked','peer','diff')):
    need(all(a[k]==b[k] for k in fields),('changed result',a,b))


def intervals(obs,step=24):
    first,prior,prev_end = None,None,None
    touches,holdings,stops = 0,0,0
    for r in obs:
        start = datetime.fromisoformat(r['decision'])+H
        if prior is not None:
            need((start-prior)>=H*step and prev_end<=start, 'overlapping exposure')
            touches += int(prev_end==start)
        first = first or start
        bounds = []
        for s in [r['symbol'],*r['peer_symbols'].split()]:
            t = r['terms'][s]
            flag = t['reason']=='stop'
            last = datetime.fromisoformat(t['exit']) + flag*H
            need(t['status']=='ok' and datetime.fromisoformat(t['entry'])==start and
                 start < last <= start+24*H, 'actual holding time')
            bounds.append(last)
            holdings += 1
            stops += int(flag)
        prior,prev_end = start,max(bounds)
    need(step==24 or not touches,'strict endpoint contact')
    return touches,holdings,stops


def record(keys,obs):
    st = stats(obs)
    return dict(**keys,n=st['n'],picked=text(st['picked']),peer=text(st['peer']),diff=text(st['diff']),
                median_pick=text(median(r['picked'] for r in obs)) if obs else '',
                median_diff=text(median(r['diff'] for r in obs)) if obs else '',
                wins=st['wins'],cash_wins=st['cash_wins'],
                ahead_cash=int(F(st['picked'])>0) if obs else '',
                ahead_peer=int(F(st['diff'])>0) if obs else '')


def exclusion(rows,items,tag):
    for k,actual in items.items():
        keep = [r for r in rows if r['decision'][:7]!=k] if tag=='drawdown' else [
            r for r in rows if r['symbol']!=k]
        need(actual['removed']==len(rows)-len(keep)>0, 'excluded rows')
        eq(stats(keep),actual)
    names = {r['decision'][:7] if tag=='drawdown' else r['symbol'] for r in rows}
    need(set(items)==names, 'missing omission')


def constituents(rows,items):
    need(set(items)==set(NAMES),'missing constituent')
    alt = {s:[] for s in NAMES}
    counts = dict.fromkeys(NAMES,0)
    for r in rows:
        peers = {s:money(r['terms'][s]) for s in r['peer_symbols'].split()}
        total = sum(peers.values())
        for s in NAMES:
            counts[s] += s in peers
            k = len(peers)-int(s in peers)
            if k:
                alt[s].append((r['picked'],(total-peers.get(s,0))/k))
    for s,retained in alt.items():
        actual = items[s]
        n = len(retained)
        need(actual['affected']==counts[s] and actual['lost']==len(rows)-n and actual['n']==n, 'peer loss')
        if n:
            a,b = (sum(v)/n for v in zip(*retained))
            need((a,b,a-b)==tuple(F(actual[k]) for k in ('picked','peer','diff')), 'peer exclusion')


def single(rows,reported):
    n = len(rows)
    need(n>=2 and reported['n']==n, 'single omission sample')
    pick = sum(r['picked'] for r in rows)
    diff = sum(r['diff'] for r in rows)
    need(sum(r['picked']<pick and r['diff']<diff for r in rows)==reported['both_positive'],
         'single omission count')
    for col,total in [('picked',pick),('diff',diff)]:
        values = [r[col] for r in rows]
        need((total-min(values))/(n-1)==F(reported['max_'+col]) and
             (total-max(values))/(n-1)==F(reported['min_'+col]), 'single omission extrema')


def evaluate():
    prior,summary,rows = inputs()
    groups = collect(rows)
    reconcile(prior,summary,groups)
    checks = {}
    names = {'|'.join(key) for key in CASES}
    for name in OWNERS:
        checks[name] = run_path(str(HERE/name/'module.py'))['analyze'](rows)
        need(set(checks[name])==names,'incomplete cells '+name)
    main,subsets,coverage = [],[],[]
    for case,obs in groups.items():
        w,f,m,p,g = case
        cid = '|'.join(case)
        keys = dict(window=w,feed=f,micro=m,utc=p,cohort=g)
        st = stats(obs)
        eq(st,checks['critic'][cid],tuple(st))
        ext = checks['extension'][cid]
        timing = intervals(obs)
        need(timing==(ext['bound_touches'],ext['holdings'],ext['stops']) and
             ext['overlaps']==ext['strict_overlaps']==0,'clock disagreement')
        census = checks['median_day'][cid]
        need(census['matched']==len(obs) and census['peer_orders']+len(obs)==timing[1] and
             census['incomplete']==census['missing']==census['unresolved']==census['clock_excluded']==0
             and census['matched']+census['refused_open']+census['refused_close']==census['nominations'],
             'rejected or unpriced')
        coverage.append(dict(**keys,**census))
        single(obs,checks['omit_jump'][cid])
        for label in ('concentration','drawdown'):
            exclusion(obs,checks[label][cid],label)
        constituents(obs,checks['peer_drop'][cid])
        main.append(dict(**record(keys,obs),touches=ext['touches'],same_coin_touches=ext['same_coin_touches'],
                         stop_terms=timing[2],min_hours=ext['min_spacing_hours'],overlaps=ext['overlaps']))
        for par in ('0','1'):
            q = [r for r in obs if r['parity']==par]
            parity = checks['horizons'][cid][par]
            eq(stats(q),parity,tuple(st))
            intervals(q,48)
            subsets.append(record(dict(**keys,subset='alternating_'+par),q))
        peer = 'binance' if f=='kucoin' else 'kucoin'
        opposite = {r['decision']:r['symbol'] for r in groups[w,peer,m,p,g]}
        for name in ('common','same_pick'):
            q = [r for r in obs if r['decision'] in opposite and
                 (name=='common' or r['symbol']==opposite[r['decision']])]
            eq(stats(q),checks['breadth'][cid][name])
            subsets.append(record(dict(**keys,subset=name),q))
    for (w,f,m),old in summary.items():
        cells = [r for r in coverage if (r['window'],r['feed'],r['micro'],r['cohort'])==(w,f,m,'all')]
        need(all(sum(r[k] for r in cells)==int(old[k]) for k in
                 ('nominations','matched','peer_orders','refused_close','refused_open',
                  'sole','failed_with_peers')),'aggregated census')
    need(len(main)==64 and len(subsets)==256 and len(coverage)==64,'missing result')
    out = {'Phases.csv':table(main),'Subsets.csv':table(subsets),'Coverage.csv':table(coverage)}
    programs = ['phase.py','report.py','test.py','API.md']+[n+'/'+p for n in OWNERS for p in ('module.py','test.py')]
    checks['receipt'] = dict(original=PIN,scope=SCOPE,verified=prior['verified'],prior_passed=prior['passed'],
                             programs={p:digest((HERE/p).read_bytes()) for p in programs},
                             files={k:digest(v) for k,v in out.items()},fresh=0,
                             failures=['|'.join(r[k] for k in ('window','feed','micro','utc','cohort'))
                                       for r in main if not (r['ahead_peer'] and r['ahead_cash'])])
    out['Checks.json']=packed(checks)
    return out

