"""Cross-check independent counting methods before exposing historical results."""
from datetime import datetime, timedelta
from events import (HERE, OWNERS, NINTH, SCOPE, PINS, PRIOR, PANELS, PANEL_IDS, RULES, D, Counter,
                    run_path, digest, packed, table, need, load, support, ledger, accounts_table,
                    contribution)


def census(cases,checks):
    output=[]
    for window in ('full','restart','combined'):
        source=[(k[2],r) for k,rows in cases.items() if window in ('combined',k[1]) for r in rows]
        for kind in ('all','wins','zec','zec_wins'):
            rows=[(f,s) for f,s in source if ('zec' not in kind or s['symbol']=='ZEC') and
                  ('wins' not in kind or D(s['net'])>0)]
            endpoints={(f,s['symbol'],s['entry'],s['exit']) for f,s in rows}
            entries={k[:3] for k in endpoints}
            times={k[1:] for k in entries}
            ref=checks['horizons'][window][kind]
            need((len(rows),len(endpoints),len(entries),len(times),len({t[:10] for _,t in times}))==
                 tuple(ref[k] for k in ('n','endpoints','entries','simultaneous','days')),'identity mismatch')
            output.append(dict(window=window,subset=kind,rows=len(rows),feed_coin_entry_exit=len(endpoints),
                               feed_coin_entry=len(entries),coin_entry=len(times),entry_days=ref['days'],
                               both_feeds=ref['both_feeds']))
    return output


def connected(cases,checks):
    # Use a sweep over active intervals to independently challenge the interval grouping.
    for feed in ('combined','kucoin','binance'):
        for kind in ('all','wins'):
            changes = Counter()
            for (_,w,f,_),rows in cases.items():
                if w!='full' or feed not in ('combined',f):
                    continue
                for r in rows:
                    if r['symbol']!='ZEC' or (kind=='wins' and D(r['net'])<=0):
                        continue
                    lo,hi = (datetime.fromisoformat(r[k]) for k in ('entry','exit'))
                    if r['reason']=='stop':
                        hi+=timedelta(hours=1)
                    need(lo<hi,'empty exposure')
                    changes[lo,1]+=1
                    changes[hi,-1]+=1
            def count(touch):
                active=components=0
                for (t,direction),n in sorted(changes.items(),key=lambda a:
                                             (a[0][0], -a[0][1] if touch else a[0][1])):
                    components+=int(active==0 and direction>0)
                    active+=direction*n
                    need(active>=0, 'negative exposure')
                need(active==0,'open exposure')
                return components
            ref=checks['extension'][feed][kind]
            need((count(False),count(True))==(ref['components'],ref['with_touch']),'interval grouping')


def verify_support(summary,dates,checks):
    for row in summary:
        panel,level = row['panel'],row['level']
        ref = checks['breadth'][panel][level]
        need(all(row[k]==ref[k] for k in ('union','traded_all','won_all','max_traded','max_won'))
             and row['at_least_one']==ref['with_common_rule'] and row['at_least_two_winners']==
             sum(v for n,v in ref['histogram']['won'].items() if int(n)>=2),'rule counts')
        if level=='days':
            other=checks['median_day'][panel]
            need(row['median_leader']==other['date'] and row['broadest']==other['broadest'] and
                 dates[panel]==checks['critic']['dates'][panel],'common date differs')
        if panel!='global' and level in ('endpoints','entries'):
            other=checks['drawdown'][panel]
            need(row['union']==other['entries' if level=='entries' else 'distinct_endpoints'],'different exits')


def compare(records,cases,checks,raw):
    for record in records:
        rule,f,m = (record[k] for k in ('rule','feed','micro'))
        label='|'.join((rule,'full',f,m))
        rows=cases[rule,'full',f,m]
        c=checks['concentration'][label]
        audit=checks['critic']['cases'][label]
        need(record['cash']==D(c['cash'])==D(audit['cash']) and
             record['zec']==D(c['zec'])==D(audit['zec']) and
             record['without_common']==D(audit['without_common']) and
             record['without_zec']==D(c['cash_without_zec']) and
             record['best_date']==c['strongest_date'] and record['best_value']==D(c['strongest_net'])
             and record['without_best']==D(c['cash_without_date']), 'settlement challenge')
        for d,new,coin in (('best_date','without_best',True),('common_date','without_common',True),
                           ('common_date','without_entire_date',False),('panel_date','without_panel',True),
                           ('broadest','without_broadest',True)):
            keep = [r for r in rows if r['entry'][:10]!=record[d] or (coin and r['symbol']!='ZEC')]
            need(record[new]==D(8)+sum(D(r['net']) for r in keep),'residual cash')
        peer=checks['peer_drop'][label]
        need(peer['winners']==record['zec_wins']==c['zec_winners'],'winner count')
        for level in ('entries','endpoints'):
            shared=[]
            for r in rows:
                if r['symbol']!='ZEC' or D(r['net'])<=0:
                    continue
                uid=r['entry'] if level=='entries' else r['entry']+'|'+r['exit']
                by_account=raw[level][uid]
                if any(by_account.get((other,f,m),D(0))>0 for other in RULES if other!=rule):
                    shared.append(r)
            field='entry' if level=='entries' else 'endpoint'
            gain=sum((D(r['net']) for r in shared),D(0))
            need(len(shared)==peer['shared_'+level] and gain==D(peer['shared_'+field+'_gain']),'shared winner')
            record['shared_'+level]=len(shared)
            record['gain_shared_'+level]=gain
        need(record['cash']-record['gain_shared_entries']==D(peer['cash_without_shared_entries']),
             'shared win deletion')


def evaluate():
    cases,accounts=load()
    source=digest(packed({'|'.join(k):v for k,v in cases.items()}))
    raw=support(cases)
    events,summary,dates=ledger(raw)
    records=accounts_table(cases,accounts,dates)
    checks={}
    for name in OWNERS:
        checks[name]=run_path(str(HERE/name/'module.py'))['analyze'](cases)
        need(source==digest(packed({'|'.join(k):v for k,v in cases.items()})), 'changed source')
    totals=census(cases,checks)
    connected(cases,checks)
    verify_support(summary,dates,checks)
    compare(records,cases,checks,raw)
    fees,audit=checks['omit_jump'],checks['critic']
    need(audit['full_n']==checks['horizons']['full']['all']['n'] and audit['n']==6762 and
         fees['restart_rows']==audit['n']-audit['full_n'] and
         fees['restart_wins']==checks['horizons']['restart']['wins']['n'] and
         fees['fee_base_rows']+fees['fee_extra_rows']==audit['n'],'repeated observations')
    results={'Census.csv':table(totals),'Events.csv':table(events),
             'Breadth.csv':table(summary),'Accounts.csv':table(records)}
    programs=['events.py','report.py','test.py','API.md']+[n+'/'+p for n in OWNERS for p in ('module.py','test.py')]
    flags={k:sum(row[k]>8 for row in records) for k in
           ('cash','without_common','without_entire_date','without_broadest','without_zec','without_best')}
    checks['receipt']=dict(ninth=NINTH,scope=SCOPE,reader=PRIOR,source_agreements=PINS,above_cash=flags,
                           programs={p:digest((HERE/p).read_bytes()) for p in programs},
                           files={n:digest(v) for n,v in results.items()},fresh=0)
    results['Checks.json']=packed(checks)
    return results

