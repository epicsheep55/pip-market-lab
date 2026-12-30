"""Reconcile saved peer-filter comparisons without market loads, repricing or new decisions."""
from collections import Counter
from decimal import Decimal as D
from io import StringIO
from pathlib import Path
import csv
import re
import runpy
import sys

HERE=Path(__file__).resolve().parent
check=runpy.run_path(str(HERE/'check.py'))
read,sha,key,pack,save,grouped,SOURCE,CASES=[check[x] for x in ('read','sha','key','pack','save','grouped','SOURCE','CASES')]
SEAL='705053a7a98842c46a4532e211da7062e65015ad9686dd2d83cb8294236ebb59'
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


def changes(case,old,new,after,groups,effect,comparison):
    details=[r for r in groups if key(r)==case]
    assert len(details)==2 and {r['assets'] for r in details}=={'ZEC','other'}
    direct=set(t for t in old if not after[t]['symbol'])
    partitions={'filtered':direct,'displaced':old.keys()-new.keys()-direct,
                'added':new.keys()-old.keys(),'retained':new.keys()&old.keys()}
    assert len(direct)==comparison['outside_signal']
    assert len(partitions['added'])==comparison['added']
    assert len(partitions['retained'])==comparison['common_daily_lots']
    assert len(direct)+len(partitions['displaced'])==comparison['removed']
    for entry in details:
        which=entry['assets']
        def keep(t):
            return ((old.get(t) or new[t])['symbol']=='ZEC')==(which=='ZEC')
        delta=D(0)
        for group,slots in partitions.items():
            events=[t for t in slots if keep(t)]
            change=sum(D(new.get(t,{'net':0})['net'])-D(old.get(t,{'net':0})['net']) for t in events)
            assert int(entry[group])==len(events) and D(entry[group+'_delta'])==change
            delta+=change
        assert D(effect[which.lower()+'_delta'])==delta
        for label,sales in [('old',old),('new',new)]:
            values=[D(x['net']) for t,x in sales.items() if keep(t)]
            assert D(effect[label+'_'+which.lower()+'_net'])==sum(values)
            assert int(effect[label+'_'+which.lower()+'_count'])==len(values)
    assert D(effect['cash_delta'])==D(comparison['delta'])==D(effect['zec_delta'])+D(effect['other_delta'])


def summary(info,create):
    effects=table('residual/Attribution.csv')
    totals=table('expansion/Totals.csv')
    groups=read(HERE/'residual/Groups.csv')
    monthly=read(HERE/'expansion/Monthly.csv')
    assert len(monthly)==80 and len(groups)==16
    old,new=[{k:grouped(folder,k) for k in ('Accounts','Sales','Reviews')} for folder in (SOURCE,HERE)]
    lines=[]
    unique={}
    for case in CASES:
        window,feed,micro=case
        a,b=old['Accounts'][case][''],new['Accounts'][case]['']
        detail=info['comparisons']['|'.join(case)]
        effect=effects[case]
        assert D(effect['old_cash'])==D(a['cash'])==D(b['control'])
        assert D(effect['new_cash'])==D(b['cash']) and D(effect['new_cash_without_zec'])==D(b['no_zec'])
        assert D(a['gross'])-D(a['cost'])==D(a['cash'])-8
        for t,review in new['Reviews'][case].items():
            if not review['used']:
                continue
            item=feed,micro,t,review['symbol']
            data=review['used'],review['status']
            assert unique.setdefault(item,data)==data
        changes(case,old['Sales'][case],new['Sales'][case],new['Reviews'][case],groups,effect,detail)
        before=calendar(case,'old',old['Sales'][case],old['Reviews'][case],monthly,a['cash'])
        after=calendar(case,'new',new['Sales'][case],new['Reviews'][case],monthly,b['cash'])
        for name,period,account in [('old',before,a),('new',after,b)]:
            prefix=name+'_'
            for field,equivalent in [('months','months'),('positive_months','active_gain'),
                    ('negative_months','active_loss'),('months_no_signal','no_signals'),
                    ('months_no_sale','no_sales'),('idle_months','fully_idle'),('boundary_lots','boundary_lots')]:
                assert int(totals[case][prefix+equivalent])==period[field]
            assert totals[case][prefix+'partial_months']=='0'
            assert D(totals[case][prefix+'cash'])==D(account['cash'])
            assert D(totals[case][prefix+'sales'])==D(account['sales'])
        assert D(totals[case]['delta_net'])==D(effect['cash_delta'])
        repeated=0
        if window=='restart':
            whole=new['Sales'][('full',feed,micro)]
            repeated=sum(t in whole and all(whole[t][k]==v for k,v in row.items() if k not in ('window','settled'))
                         for t,row in new['Sales'][case].items())
            assert repeated==int(b['sales'])
            assert {t for t in whole if t>='2026-08-01T00:00Z'}==new['Sales'][case].keys()
        values=dict(window=window,feed=feed,micro=micro,days=detail['days'],hours=detail['hours'],
                    reviews=sum(detail['counts'].values()),original=detail['original'],
                    retained=detail['retained'],rejected=detail['rejected'],
                    busy=detail['counts'].get('busy',0),late=detail['counts'].get('late',0),
                    refused_close=b['refused_close'],refused_open=b['refused_open'],
                    sales=b['sales'],original_sales=a['sales'],restart_repeated=repeated,
                    cash=b['cash'],daily=a['cash'],delta=detail['delta'],passive=b['passive'],
                    net=D(b['cash'])-8,gross=b['gross'],cost=b['cost'],original_cost=a['cost'],
                    no_best=b['no_best'],top=b['top'],no_asset=b['no_asset'],no_zec=b['no_zec'],
                    zec_sales=effect['new_zec_count'],zec_net=effect['new_zec_net'],
                    other_net=effect['new_other_net'],zec_change=effect['zec_delta'],other_change=effect['other_delta'],
                    common=detail['common_daily_lots'],direct_removals=detail['outside_signal'],
                    displaced=detail['removed']-detail['outside_signal'],added=detail['added'],
                    original_positive_months=before['positive_months'],**after,
                    missing=b['missing'],unresolved=b['unresolved'],outstanding_debit=b['outstanding_debit'],
                    failed=' '.join(k for k,v in sorted(detail['tests'].items()) if not v))
        lines.append(values)
    out=StringIO(newline='')
    writer=csv.DictWriter(out,fieldnames=list(lines[0]),lineterminator='\n')
    writer.writeheader()
    writer.writerows(lines)
    draft=table('OverlapDraft.csv')
    for row in csv.DictReader(StringIO(out.getvalue())):
        prior=draft[key(row)]
        assert prior['restart_repeated']=='0'
        assert {**prior,'restart_repeated':row['restart_repeated']}==row
    print('Summary.csv',save('Summary.csv',out.getvalue().encode('ascii'),create))
    print('Unique price keys',len(unique),Counter(s for _,s in unique.values()))
    return lines,unique


def verify(mode):
    assert sha(HERE/'Agreement.json')==SEAL
    info=check['reconcile'](False)
    rows,unique=summary(info,mode!='check')
    if mode=='summary':
        return
    trace=read(HERE/'recovery/Trace.csv')
    assert len(trace)==4 and {r['origin'] for r in trace}=={'total','prior_studies','other_archive','supplemental'}
    for entry in trace:
        def origin(label):
            return {'archive':'other_archive','opportunity':'supplemental'}.get(label,'prior_studies')
        observed=Counter(outcome for code,outcome in unique.values()
                         if entry['origin'] in ('total',origin(code)))
        all_uses=sum(n for code,n in info['pricing'].items() if entry['origin'] in ('total',origin(code)))
        assert sum(observed.values())==int(entry['unique_used'])==all_uses-int(entry['restart_repeats'])
        assert int(entry['lookups'])==all_uses and int(entry['funded'])==observed['bought']
        assert int(entry['refused_close'])==observed['close'] and int(entry['refused_open'])==observed['open']
    report=(HERE/'Review.md').read_text(encoding='utf-8').replace('−','-')
    for x in rows:
        labels=[x['window'].title(),{'kucoin':'KuCoin','binance':'Binance'}[x['feed']],
                'Base' if x['micro']=='0' else 'Extra',x['sales']]
        values=[format(D(x[k]),'.4f') for k in ('daily','cash','passive','no_best','no_asset')]
        assert '| '+' | '.join(labels+values)+' |' in report,labels
    for path in HERE.rglob('*.md'):
        for link in re.findall(r'\]\(([^)]+)\)',path.read_text(encoding='utf-8')):
            if link!='Release.json':
                assert (path.parent/link).exists(),(path,link)
    files={f.relative_to(HERE).as_posix():sha(f) for f in sorted(HERE.rglob('*'))
           if f.is_file() and f.name!='Release.json'}
    price_groups=Counter(source+'|'+status for source,status in unique.values())
    result=dict(historical=True,passed=info['passed'],new_quote_pairs=0,accepted_for_live_use=False,
                key=['window','feed','micro'],agreement=SEAL,verified=info['verified'],
                cases=8,completed_month_pairs=80,original_days=487,restart_days=122,overlapping=True,
                unique_reused_price_records=len(unique),unique_by_origin_and_result=dict(price_groups),
                owners=OWNERS,files=files)
    print('Release.json',save('Release.json',pack(result),mode=='create'))


if __name__=='__main__':
    if not __debug__ or sys.version_info[:2]!=(3,12) or sys.argv[1:] not in ([],['summary'],['create']):
        raise SystemExit('Use Python 3.12 -B -I -S')
    verify(sys.argv[1] if len(sys.argv)>1 else 'check')
