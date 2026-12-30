"""PIP-391. Verify every block and keep compact outputs."""
from blocks import (HERE, ROOT, SCOPE, ARCHIVE, PREVIOUS, OWNERS, DATES, RULES, PANELS,
                    D, run_path, library, digest, packed, table, read, json, need,
                    inputs, results, pinned, net)


def cause_proofs(cases,checks):
    """Verify the source of the first divergence without requesting or simulating prices."""
    def doc(num):
        path=ROOT/'ideas'/('round'+num)
        return path,json.loads(pinned(path/'Agreement.json',library['PINS']['r'+num]))
    p,a=doc('31')
    shadow={(r['window'],r['feed'],r['decision']):r
            for r in read(pinned(p/'breadth/Ledger.csv',a['ledger']))}
    p,a=doc('43')
    renewal={(r['window'],r['feed'],r['micro'],r['decision']):r
             for r in read(pinned(p/'Renewals.csv',a['files']['Renewals.csv']))}
    for rule in RULES:
        for f,m in PANELS:
            key=rule+'|'+f+'|'+m
            trace=checks['peer_drop'][key]
            first=trace['first']
            need(trace['different_reviews']+trace['agreements']==488,'review count')
            if not first:
                need(trace['mechanism']=='none' and not trace['first_buy_change'],'unexplained divergence')
                continue
            need(trace['first_buy_change']==first and trace['first_reset_status']=='bought',
                 'first difference not a purchase')
            if rule=='r25':
                hit=trace['blockers'][0]
                sale,=[s for s in cases[rule,'full',f,m] if s['entry']==hit['entry']]
                need(hit['reason']=='budget' and hit['inherited'] and sale['symbol']==trace['first_reset_pick']
                     and sale['exit']<first and D(sale['debit'])==D(hit['debit']),'budget evidence')
            elif rule=='r31':
                main,reset=(shadow[w,f,first] for w in ('full','restart'))
                need(main['symbol']==reset['symbol']==trace['first_reset_pick'] and main['keep']=='0'
                     and reset['keep']=='1' and min(D(main['base']),D(main['extra']))<=0
                     and min(D(reset['base']),D(reset['extra']))>0,'selection history')
                trace['history_counts']=[int(main['count']),int(reset['count'])]
                trace['history_extra']=[main['extra'],reset['extra']]
            elif rule=='r43':
                inherited=trace['blockers'][0]
                buy,=[r for r in cases[rule,'full',f,m] if r['entry']==inherited['entry']]
                record=renewal['full',f,m,buy['decision']]
                need(record['status']=='extended' and record['symbol']==buy['symbol'] and
                     record['review']<first<=buy['exit'] and inherited['inherited']
                     and inherited['requires_extension'],'renewal evidence')
                trace['renewed_at']=record['review']
            else:
                raise ValueError('undocumented reset effect')


def verify_block(row,checks,key):
    block=row['block']
    clock,money,cov=(checks[name][key][block] for name in ('extension','horizons','median_day'))
    crit,coin,split=(checks[name][key]['blocks'][block] for name in ('critic','concentration','drawdown'))
    need(clock['days']==row['days'] and clock['reviews']==4*row['days'] and clock['bought']==row['buys']
         and not clock['missing'] and not clock['partial'] and not clock['reentry_violations']
         and all(row[k]==clock[k] for k in ('unpaid_in','unpaid_out')), 'calendar')
    need(row['sales']==crit['n']==coin['n']==cov['n'] and cov['count_months']==4 and
         row['net']==D(crit['net'])==D(cov['net']) and row['no_coin']==D(crit['no_coin'])==
         D(coin['no_coin']) and row['top_net']==D(coin['top_net']), 'block realized')
    need(row['inherited']==D(split['inherited_net'])==D(money['carry_net']) and
         row['within']==D(split['within_net']) and row['inherited_symbol']==money['carry_symbol'] and
         row['inherited_entry']==money['carry_entry'] and row['inherited_exit']==money['carry_exit'],
         'boundary treatment')
    need(row['free_change']==D(crit['flow'])==D(money['flow']) and
         all(row[k]==D(money[s]) for k,s in (('free_open','opening'),('free_close','closing'),
         ('outstanding_in','debit_in'),('outstanding_out','debit_out'))),'cash flow')
    row.update(positive_months=cov['positive_months'],empty_months=cov['empty_months'],min_free=money['min_cash'])


def compare_history(row,ledgers,checks,key):
    critic,coin,drop,within,overlap,trace=(checks[n][key] for n in
        ('critic','concentration','omit_jump','drawdown','breadth','peer_drop'))
    need(critic['top']==coin['top']==row['top'] and D(coin['amount'])==row['top_net']
         and drop['best']==row['best'] and D(drop['best_net'])==row['best_net'] and
         D(drop['remaining'])==row['no_best'] and drop['positive_blocks']==row['positive'] and
         coin['no_coin_positive_blocks']==row['positive_no_coin'],'block concentration')
    for b in 'ABCD':
        need(D(drop['residuals'][b])==row['net']-ledgers[b]['net'],'omission')
    for field in ('prior','delta','end_delta'):
        need(D(critic[field])==row[field]==D(within[field]),'ending identity')
    need(row['delta']==D(overlap['delta']) and row['inherited']==D(overlap['carry_net']) and
         row['within_delta']==D(overlap['changed_delta'])+D(overlap['full_only_net'])-
         D(overlap['reset_only_net']),'reset delta')
    need(overlap['carry_n']+overlap['exact_n']+overlap['changed_n']+overlap['full_only_n']==ledgers['D']['sales']
         and overlap['exact_n']+overlap['changed_n']+overlap['reset_only_n']==ledgers['R']['sales'],
         'reset coverage')
    row.update({f:overlap[f] for f in ('carry_n','exact_n','changed_n','changed_delta','full_only_n',
                                       'full_only_net','reset_only_n','reset_only_net')})
    row.update({f:trace[f] for f in ('mechanism','first','first_full_status','first_reset_status',
                                    'first_reset_pick','different_reviews','different_buys')})


def summary(rows,history,checks):
    data={}
    for label in DATES:
        g=[x for x in rows if x['block']==label]
        data[label]=dict(days=g[0]['days'],accounts=len(g),sales=sum(x['sales'] for x in g),
                         buys=sum(x['buys'] for x in g),positive=sum(x['net']>0 for x in g),
                         positive_no_coin=sum(x['no_coin']>0 for x in g),
                         positive_within=sum(x['within']>0 for x in g),
                         incoming=sum(x['outstanding_in']>0 for x in g),
                         outgoing=sum(x['outstanding_out']>0 for x in g),
                         flow_differs=sum(x['net']!=x['free_change'] for x in g),
                         empty=sum(x['sales']==0 for x in g))
    return dict(blocks=data,full_positive=sum(x['net']>0 for x in history),
                all_positive=sum(x['positive']==4 for x in history),
                after_strongest_block=sum(x['no_best']>0 for x in history),
                different_reviews=sum(x['different_reviews'] for x in history),
                exact_repeats=sum(x['exact_n'] for x in history),
                prior_drives_positive=sum(x['net']>0>=x['final_net'] for x in history),
                positive_deltas=sum(x['delta']>0 for x in history),negative_deltas=sum(x['delta']<0 for x in history),
                equal_deltas=sum(x['delta']==0 for x in history),
                evidence={k:{name:data[name] for name in ('history_counts','history_extra','renewed_at','blockers')
                             if name in data} for k,data in checks['peer_drop'].items() if data['first']})


def evaluate():
    cases,accounts=inputs()
    fingerprint=digest(packed({'|'.join(k):v for k,v in cases.items()}))
    rows,history=results(cases,accounts)
    checks={}
    for name in OWNERS:
        checks[name]=run_path(str(HERE/name/'module.py'))['analyze'](cases)
        need(len(checks[name])==36 and fingerprint==digest(packed({'|'.join(k):v for k,v in cases.items()})),
             'coverage or modified inputs')
    cause_proofs(cases,checks)
    def cid(r):
        return '|'.join(r[k] for k in ('rule','feed','micro'))
    for row in rows:
        verify_block(row,checks,cid(row))
    for row in history:
        key=cid(row)
        compare_history(row,{r['block']:r for r in rows if cid(r)==key},checks,key)
    need(len(rows)==180 and len(history)==36 and sum(r['sales'] for r in rows)==6762 and
         sum(r['days']*4 for r in rows)==87696,'overall census')
    outputs={'Blocks.csv':table(rows),'Histories.csv':table(history)}
    compact=summary(rows,history,checks)
    scripts=['blocks.py','report.py','test.py','API.md']+[n+'/'+p for n in OWNERS for p in ('module.py','test.py')]
    compact['receipt']=dict(scope=SCOPE,archive_reader=ARCHIVE,inputs=PREVIOUS,agreements=library['PINS'],
                            tables={k:digest(v) for k,v in outputs.items()},
                            programs={s:digest((HERE/s).read_bytes()) for s in scripts},
                            new_observations=0)
    outputs['Result.json']=packed(compact)
    return outputs

