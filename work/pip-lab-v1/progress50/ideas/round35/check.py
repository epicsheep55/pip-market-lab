"""Reconcile saved six-hour exit comparisons without market loads, repricing or new decisions."""
from collections import Counter
from decimal import Decimal as D
from io import StringIO
from pathlib import Path
import csv
import re
import runpy
import sys

HERE=Path(__file__).resolve().parent
check=runpy.run_path(str(HERE/'reconcile.py'))
read,sha,key,pack,save,grouped,SOURCE,CASES=[check[x] for x in ('read','sha','key','pack','save','grouped','SOURCE','CASES')]
SEAL='e5577d6b2cec657d6e68a120893e173d52da9f8692044e4a18317848bef96b4e'
OWNERS=['ideas','steady','dip','breadth','downside','recovery','retest','critic','expansion','residual']


def table(name):
    rows=read(HERE/name)
    joined={key(row):row for row in rows}
    assert set(joined)==set(CASES) and len(rows)==len(CASES)
    return joined


def calendar(case,side,records,reviews,monthly,cash):
    rows=[r for r in monthly if key(r)==case]
    assert len(rows)==len({r['month'] for r in rows})==(16 if case[0]=='full' else 4)
    free=D(8)
    totals=Counter()
    for r in rows:
        m=r['month']
        bills=[s for s in records.values() if s['entry'][:7]==m]
        sales=[s for s in records.values() if s['exit'][:7]==m]
        incoming=[s for s in records.values() if s['entry'][:7]<m<=s['exit'][:7]]
        outgoing=[s for s in records.values() if s['entry'][:7]<=m<s['exit'][:7]]
        slots=[s for t,s in reviews.items() if t[:7]==m]
        signals=sum(bool(s['symbol']) for s in slots)
        credits=sum(D(s['credit']) for s in sales)
        debits=sum(D(s['debit']) for s in bills)
        net=sum(D(s['net']) for s in sales)
        values=dict(reviews=len(slots),signals=signals,buys=len(bills),sales=len(sales),
                    credits=credits,debits=debits,cash_start=free,cash_end=free+credits-debits,
                    net=net,debit_in=sum(D(s['debit']) for s in incoming),
                    debit_out=sum(D(s['debit']) for s in outgoing),no_signals=int(not signals),
                    no_sales=int(not sales),fully_idle=int(not bills and not incoming))
        assert len(slots)==int(r[side+'_days'])*4 and len(outgoing)<=1
        for col,value in values.items():
            assert D(r[side+'_'+col])==value,(case,side,m,col)
        free=values['cash_end']
        totals.update(months=1,positive_months=int(net>0),negative_months=int(net<0),
                      months_no_signal=values['no_signals'],months_no_sale=values['no_sales'],
                      idle_months=values['fully_idle'],boundary_lots=len(outgoing))
    assert free==D(cash)
    return dict(totals)


def changes(k,before,after,old,new,effect,groups):
    common=set(old)&set(new)
    different={d for d in common if new[d]['reason']=='early'}
    added=new.keys()-old.keys()
    removed=old.keys()-new.keys()
    direct=set()
    for d in added:
        assert before[d]['status']=='busy'
        blocker,=[t for t,s in old.items() if s['entry']<=d<=s['exit']]
        if blocker in common:
            assert blocker in different and new[blocker]['exit']<d
            direct.add(d)
    for d in removed:
        assert after[d]['status']=='busy'
        blocker,=[t for t,s in new.items() if s['entry']<=d<=s['exit']]
        assert blocker in added
    for d in common:
        assert old[d]['entry']==new[d]['entry'] and old[d]['symbol']==new[d]['symbol']
        assert all(D(old[d][f])==D(new[d][f]) for f in ('units','debit','cap'))
        if d not in different:
            assert old[d]['exit']==new[d]['exit'] and D(old[d]['net'])==D(new[d]['net'])
    def amount(book,events):
        return sum((D(book[d]['net']) for d in sorted(events)),D(0))
    for group in groups+[effect]:
        coin=group.get('assets')
        times={d for d in old.keys()|new.keys() if not coin or ((old.get(d) or new[d])['symbol']=='ZEC')==(coin=='ZEC')}
        for name,events in [('common',common),('added',added),('removed',removed),('changed',different)]:
            assert len(events&times)==int(group[name])
        changed=amount(new,different&times)-amount(old,different&times)
        removed_delta=-amount(old,removed&times)
        added_delta=amount(new,added&times)
        assert D(group['changed_delta'])==changed and D(group['removed_delta'])==removed_delta
        assert D(group['added_delta'])==added_delta
        assert D(group['total_delta'])==changed+removed_delta+added_delta
        if coin:
            assert D(group['old_net'])==amount(old,old.keys()&times)
            assert D(group['new_net'])==amount(new,new.keys()&times)
            assert D(effect[coin.lower()+'_delta'])==D(group['total_delta'])
            assert int(group['added_after_early'])==len(direct&times)
            assert int(group['added_after_removal'])==len((added-direct)&times)
    return dict(common=len(common),changed=len(different),changed_delta=changed,
                changed_improved=sum(D(new[t]['net'])>D(old[t]['net']) for t in different),
                changed_worse=sum(D(new[t]['net'])<D(old[t]['net']) for t in different),
                original_won=sum(D(old[t]['net'])>0 for t in different),
                changed_original_net=amount(old,different),changed_new_net=amount(new,different),
                removed=len(removed),removed_delta=removed_delta,added=len(added),added_delta=added_delta,
                added_direct=len(direct),turnover_delta=added_delta+removed_delta)


def summary(info,create):
    effects=table('residual/Attribution.csv')
    totals=table('expansion/Totals.csv')
    groups=read(HERE/'residual/Groups.csv')
    months=read(HERE/'expansion/Monthly.csv')
    overlap=read(HERE/'expansion/Overlap.csv')
    assert len(groups)==16 and len(months)==80 and len(overlap)==8
    old,new=[{n:grouped(folder,n) for n in ('Accounts','Reviews','Sales')} for folder in (SOURCE,HERE)]
    tests=grouped(HERE,'Assessments')
    rows=[]
    for k in CASES:
        w,f,m=k
        a,b=old['Accounts'][k][''],new['Accounts'][k]['']
        original,trial=old['Sales'][k],new['Sales'][k]
        detail=info['comparisons']['|'.join(k)]
        paired=[g for g in groups if key(g)==k]
        assert len(paired)==2 and {g['assets'] for g in paired}=={'ZEC','other'}
        grouped_effects=changes(k,old['Reviews'][k],new['Reviews'][k],original,trial,effects[k],paired)
        delta=D(b['cash'])-D(a['cash'])
        assert delta==D(effects[k]['total_delta'])==D(detail['delta'])
        assert delta==grouped_effects['changed_delta']+grouped_effects['turnover_delta']
        assert delta==D(effects[k]['zec_delta'])+D(effects[k]['other_delta'])
        gross_delta=D(b['gross'])-D(a['gross'])
        cost_delta=D(b['cost'])-D(a['cost'])
        assert gross_delta-cost_delta==delta
        for label,arm in [('old',old),('new',new)]:
            ac=arm['Accounts'][k]['']
            data=calendar(k,label,arm['Sales'][k],arm['Reviews'][k],months,ac['cash'])
            for name,other in [('months','months'),('positive_months','active_gain'),('negative_months','active_loss'),
                               ('months_no_signal','no_signals'),('months_no_sale','no_sales'),('idle_months','fully_idle'),
                               ('boundary_lots','boundary_lots')]:
                assert int(totals[k][label+'_'+other])==data[name]
            assert totals[k][label+'_partial_months']=='0'
            assert D(totals[k][label+'_cash'])==D(ac['cash'])
            if label=='old':
                old_positive=data['positive_months']
            repeated=0
            if w=='restart':
                row,=[x for x in overlap if (x['study'],x['feed'],x['micro'])==(label,f,m)]
                prior=arm['Sales'][('full',f,m)]
                repeated=sum(t in prior and all(prior[t][n]==v for n,v in s.items() if n not in ('window','settled'))
                             for t,s in arm['Sales'][k].items())
                assert repeated==int(row['identical'])==int(ac['sales'])
                assert int(row['same_status'])==488 and not D(row['restart_minus_full'])
        assessment=detail['assessments']
        early={t for t,s in trial.items() if s['reason']=='early'}
        assert len(early)==int(totals[k]['new_early'])
        early_net=sum(D(trial[t]['net']) for t in early)
        assert early_net==D(totals[k]['new_early_net'])
        gap=sum(D(trial[t]['credit'])-D(tests[k][t]['estimate']) for t in early)
        assert assessment.get('request',0)==len(early)+sum(trial[t]['reason']=='stop' and
                            tests[k][t]['status']=='request' for t in trial)
        datum=dict(window=w,feed=f,micro=m,days=detail['days'],hours=detail['hours'],
                   reviews=sum(detail['counts'].values()),nominated=detail['original'],
                   busy=detail['counts'].get('busy',0),late=detail['counts'].get('late',0),
                   refused_close=b['refused_close'],refused_open=b['refused_open'],
                   requests=assessment.get('request',0),early=len(early),early_net=early_net,
                   estimate_to_sale=gap,stops=b['stops'],ordinary=detail['exits'].get('time',0),
                   original_sales=a['sales'],sales=b['sales'],positive=b['positive'],restart_repeated=repeated,
                   cash=b['cash'],daily=a['cash'],delta=delta,passive=b['passive'],net=D(b['cash'])-8,
                   gross=b['gross'],cost=b['cost'],original_cost=a['cost'],original_gross=a['gross'],
                   gross_delta=gross_delta,cost_delta=cost_delta,
                   no_best=b['no_best'],top=b['top'],no_asset=b['no_asset'],no_zec=b['no_zec'],
                   zec_net=detail['net_by_symbol']['ZEC'],zec_delta=effects[k]['zec_delta'],
                   other_delta=effects[k]['other_delta'],**grouped_effects,
                   original_positive_months=old_positive,**data,missing=b['missing'],unresolved=b['unresolved'],
                   outstanding_debit=b['outstanding_debit'],failed=' '.join(name for name,v in detail['tests'].items() if not v))
        rows.append(datum)
    buffer=StringIO(newline='')
    out=csv.DictWriter(buffer,fieldnames=list(rows[0]),lineterminator='\n')
    out.writeheader()
    out.writerows(rows)
    print('Summary.csv',save('Summary.csv',buffer.getvalue().encode('ascii'),create))
    for x in rows:
        labels=[x['window'].title(),{'kucoin':'KuCoin','binance':'Binance'}[x['feed']],
                'Base' if x['micro']=='0' else 'Extra',x['sales']]
        values=[format(D(x[k]),'.4f') for k in ('gross','cost','cash','daily','passive','no_best','no_asset')]
        yield '| '+' | '.join(labels+values)+' |'


def verify(mode):
    assert sha(HERE/'Agreement.json')==SEAL
    info=check['reconcile'](False)
    table_rows=list(summary(info,mode!='check'))
    if mode=='summary':
        print(*table_rows,sep='\n')
        return
    report=(HERE/'Review.md').read_text(encoding='utf-8').replace('−','-')
    for line in table_rows:
        assert line in report,line
    for path in HERE.rglob('*.md'):
        for link in re.findall(r'\]\(([^)]+)\)',path.read_text(encoding='utf-8')):
            if link!='Release.json':
                assert (path.parent/link).exists(),(path,link)
    files={f.relative_to(HERE).as_posix():sha(f) for f in sorted(HERE.rglob('*'))
           if f.is_file() and f.name!='Release.json'}
    result=dict(historical=True,passed=info['passed'],new_quote_pairs=0,accepted_for_live_use=False,
                key=['window','feed','micro'],agreement=SEAL,verified=info['verified'],
                cases=8,completed_month_pairs=80,original_days=487,restart_days=122,overlapping=True,
                schedule=info['schedule'],hours=info['hours'],unique_funded=info['unique_funded'],
                unique_early_sales=info['unique_early_sales'],owners=OWNERS,files=files)
    print('Release.json',save('Release.json',pack(result),mode=='create'))


if __name__=='__main__':
    if not __debug__ or sys.version_info[:2]!=(3,12) or sys.argv[1:] not in ([],['summary'],['create']):
        raise SystemExit('Use Python 3.12 -B -I -S')
    verify(sys.argv[1] if len(sys.argv)>1 else 'check')
