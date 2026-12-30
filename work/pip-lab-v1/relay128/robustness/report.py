"""Build PIP-439 cash attribution and exact audit records in memory."""
from importlib import import_module
from io import StringIO
from burst import (HOURS,HOME,KEYS,IDEAS,START,DURATIONS,RELEASE,SCOPE,D,H,END,
                   compare,controls,solve,validate_inputs,overlap,datetime,money,
                   stamp,sha256,sha,csv,json)
from extension.module import load
from critic.module import analyze as independent


ASSIGNMENTS=[
    ('robustness','Rolling hourly attribution, common interval proof and verification','burst.py'),
    ('extension','Reconcile 24 original accounts, sales, reviews and archival pins','extension/module.py'),
    ('horizons','Audit stops and carried positions at both edges','horizons/module.py'),
    ('median_day','Check midnight anchoring and clipping at calendar boundaries','median_day/module.py'),
    ('drawdown','Rebuild kept cash from debits and credits and retain losses separately','drawdown/module.py'),
    ('breadth','Compare paired charges using the same dates and changed units','breadth/module.py'),
    ('concentration','Identify leading coins, wins and largest individual sale','concentration/module.py'),
    ('peer_drop','Transfer the exact interval to the other execution source','peer_drop/module.py'),
    ('omit_jump','Count sparse coverage, tied starts and distinct settlement sets','omit_jump/module.py'),
    ('critic','Independent integer sweep and exhaustive verification of records','critic/module.py')]
OWNERS=[dict(id=name,task=role,file=path) for name,role,path in ASSIGNMENTS]


def encode(obj):
    return (json.dumps(obj,indent=2,sort_keys=True,allow_nan=False,ensure_ascii=True)+'\n').encode('ascii')


def table(rows):
    s=StringIO(newline='')
    out=csv.DictWriter(s,fieldnames=list(rows[0]),lineterminator='\n')
    out.writeheader()
    for r in rows:
        assert r.keys()==rows[0].keys()
        out.writerow(r)
    return s.getvalue().encode('ascii')


def common(cases,best,sparse):
    """Intersection of tied dates. No sums across ledgers or secondary winners."""
    result={}
    for w in START:
        labels=[]
        sets={}
        for k in KEYS:
            if k[1]!=w:
                continue
            s=sparse['|'.join(k)]
            first=datetime.fromisoformat(s['first_best'])
            last=datetime.fromisoformat(s['last_best'])
            assert first==datetime.fromisoformat(best[k]['start'])
            assert s['best_sets']==1 and (last-first)//H+1==best[k]['ties']==s['best_starts']
            labels.append((first,last))
            sets[k]=tuple(x['exit'] for x in cases[k]['sales']
                          if best[k]['start']<=x['exit']<best[k]['end'])
        first=max(x[0] for x in labels)
        last=min(x[1] for x in labels)
        n=max(0,(last-first)//H+1)
        for i in range(n):
            left=stamp(first+i*H)
            right=stamp(first+(i+HOURS)*H)
            for k,exits in sets.items():
                selected=[x for x in cases[k]['sales'] if left<=x['exit']<right]
                assert tuple(x['exit'] for x in selected)==exits
                assert sum(D(x['net']) for x in selected)==D(best[k]['net'])
        result[w]=dict(first=stamp(first) if n else '',last=stamp(last) if n else '',count=n)
    return result


def generate():
    controls()
    source=validate_inputs()
    cases=load()
    best=solve(cases,source)
    compare(best,independent())
    checks={owner:import_module(owner+'.module').analyze(cases,best)
             for owner,_,_ in ASSIGNMENTS if owner not in ('critic','extension','robustness')}
    checks['overlap']=overlap(cases)
    common_dates=common(cases,best,checks['omit_jump'])
    from critic.common import common as independent_common
    assert common_dates==independent_common()
    rows=[]
    constituents=[]
    for k in KEYS:
        hold,w,feed,fee=k
        key='|'.join(k)
        d,h,c,t,s=(checks[n][key] for n in ('drawdown','horizons','concentration','median_day','omit_jump'))
        fee_pair=checks['breadth']['|'.join((hold,w,feed))]
        cross=checks['peer_drop']['|'.join((hold,w,fee))]
        own=cross[feed+'_interval']['own']
        other=cross[('kucoin' if feed=='binance' else 'binance')+'_interval']['other']
        a=best[k]
        assert a['count']==d['removed_n']==c['n']==h['n']==own['count']
        assert D(a['net'])==D(h['net'])==D(c['net'])==D(d['removed_net'])==D(own['net'])
        assert D(a['remaining'])==D(d['kept_cash'])==D(t['hourly_after'])==D(own['cash_after'])
        assert s['windows']==(END-START[w])//H-HOURS+1==s['empty']+s['one']+s['multiple']
        assert a['start']==fee_pair['base_start' if fee=='0' else 'higher_start']
        assert int(source[k]['stops'])==h['stops']+h['outside_stops']
        assert D(other['cash_after'])==D(a['cash'])-max(0,D(other['net']))
        ids=dict(hold=hold,window=w,feed=feed,micro=fee)
        sales=cases[k]['sales']
        included=[x for x in sales if a['start']<=x['exit']<a['end']]
        assert len(included)==a['count'] and sum(D(x['net']) for x in included)==D(a['net'])
        constituents.extend(dict(ids,**{f:x[f] for f in
             'decision symbol entry exit reason units debit credit net'.split()}) for x in included)
        rows.append(dict(ids,sales=len(sales),stops=int(source[k]['stops']),**a,
                         before=D(a['cash'])>8,above_8=D(a['remaining'])>8,
                         erased=D(a['cash'])>8>=D(a['remaining']),top_coin=c['top_coin'],
                         top_net=c['top_coin_net'],best_sale=c['best_sale'],inherited=h['inherited'],
                         burst_stops=h['stops'],wins_only=d['winners_only_cash'],midnight=t['midnight_after'],
                         other_source_dates=other['cash_after'],cross_month=t['cross_month'],
                         month_clipping_loss=t['month_clipping_loss'],windows=s['windows'],
                         empty=s['empty'],one=s['one'],best_sets=s['best_sets']))
    totals={}
    for w in START:
        group=[x for x in rows if x['window']==w]
        totals[w]={f:sum(x[f] for x in group) for f in (
            'before','above_8','erased','sales','windows','empty','one','stops','burst_stops','inherited','cross_month')}
        totals[w].update(accounts=len(group),minimum=money(min(D(x['remaining']) for x in group)),
            maximum=money(max(D(x['remaining']) for x in group)),
            transferred_above_8=sum(D(x['other_source_dates'])>8 for x in group),
            winners_only_above_8=sum(D(x['wins_only'])>8 for x in group),
            midnight_above_8=sum(D(x['midnight'])>8 for x in group))
    audit=dict(agreed_cases=len(best),verified_reviews=4*3*(487+122)*4,
        settlement_rows=sum(x['sales'] for x in rows),
        restart_repeats=sum(x['repeats'] for x in checks['overlap'].values()),
        verified_hourly_starts=sum(x['windows'] for x in rows),
        changed_fee_windows=sum(x['window_moved'] for x in checks['breadth'].values()),
        fee_unit_changes=sum(x['changed_lots'] for x in checks['breadth'].values()),
        fee_exit_changes=sum(x['changed_exits'] for x in checks['breadth'].values()))
    assert audit['settlement_rows']==1624 and audit['verified_hourly_starts']==171384
    files={'Cases.csv':table(rows),'Members.csv':table(constituents),'Details.json':encode(checks),
           'Owners.json':encode(OWNERS)}
    result=dict(study='PIP-439',precedent='PIP-433',forward_sales=0,accepted_for_live_use=False,
        decision='No hold retains gains across both starts, sources and charges after subtracting the best 168 hours.',
        summary=totals,audit=audit,common_best_utc_starts=common_dates,cases=rows,
        inputs=dict(scope=SCOPE,pip433_release=RELEASE,durations=DURATIONS,
                sales={r:sha(IDEAS/r/'Sales.csv') for r in ('round47','round61','round59')}),
        files={p:sha256(data).hexdigest() for p,data in files.items()},
        methods={p.relative_to(HOME).as_posix():sha(p) for p in sorted(HOME.rglob('*.py'))})
    assert all(any(not x['above_8'] for x in rows if x['hold']==h) for h in ('24','48','72'))
    files['Result.json']=encode(result)
    return files
