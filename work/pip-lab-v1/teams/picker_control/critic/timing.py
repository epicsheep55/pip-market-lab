"""Separate suppressed starts, lot size changes and realized changes across month boundaries."""
from pathlib import Path
from collections import defaultdict
from itertools import product
from datetime import datetime,timezone
import sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import oracle as o
from fixtures import FEES,START,month,write_table,save,digest,check_runtime,H


def moment(t):
    return datetime.fromtimestamp(t,timezone.utc).strftime('%Y-%m-%dT%H:%MZ')


def attribution(a,b):
    left={o.matchkey(x):x for x in a}
    right={o.matchkey(x):x for x in b}
    assert len(left)==len(a) and len(right)==len(b)
    rows=[]
    for identity in sorted(left.keys()|right.keys(),key=lambda key:(key[1],key[0],key[3])):
        l,r=left.get(identity,{}),right.get(identity,{})
        record=l or r
        status='shared' if l and r else 'target_only' if l else 'baseline_only'
        if l and r:
            assert l['ratio']==r['ratio']
        delta=l.get('net',0)-r.get('net',0)
        rows.append(dict(symbol=record['symbol'],decision=moment(record['decision']),
                         entry=moment(record['entry']),sale=moment(record['observed']),reason=record['kind'],
                         match=status,target_role=l.get('role'),baseline_role=r.get('role'),
                         target_stake=l.get('stake'),baseline_stake=r.get('stake'),
                         target_net=l.get('net'),baseline_net=r.get('net'),delta=delta,
                         gross_change=l.get('gross',0)-r.get('gross',0),
                         fees_change=l.get('fees',0)-r.get('fees',0)))
        assert delta==rows[-1]['gross_change']-rows[-1]['fees_change']
    changes={}
    for name in ['shared','target_only','baseline_only']:
        part=[r for r in rows if r['match']==name]
        changes[name+'_delta']=sum(x['delta'] for x in part)
        changes[name+'_count']=len(part)
    delta=sum(x['net'] for x in a)-sum(x['net'] for x in b)
    assert sum(x['delta'] for x in rows)==delta
    return dict(target_sales=len(a),baseline_sales=len(b),delta=delta,**changes,
                shared_size_changes=sum(x['match']=='shared' and x['target_stake']!=x['baseline_stake'] for x in rows),
                same_ledger=int(a==b)),rows


def strongest(orders):
    by_asset=defaultdict(int)
    by_sale=defaultdict(int)
    for x in orders:
        by_asset[x['symbol']]+=x['net']
        by_sale[month(x['observed'])]+=x['net']
    best=max(orders,key=lambda x:x['net'])
    return dict(sale=moment(best['observed']),symbol=best['symbol'],sale_net=best['net'],
                asset=max(by_asset,key=by_asset.get),asset_net=max(by_asset.values()),
                month=max(by_sale,key=by_sale.get),month_net=max(by_sale.values()))


def effects():
    o.source()
    details=[]
    scenarios=[]
    monthly_rows=[]
    examples={}
    for phase in ('validation','later'):
        policies,_,patterns,_=o.schedules(phase)
        for size,cost in product(o.SIZES,FEES):
            meta=dict(phase=phase,size=size,cost=cost)
            block={p:o.simulate(phase,policies[p],size,cost) for p in ('Monthly','Matched10','Always10','Seeded')}
            m,g,a=[block[p][0] for p in ('Monthly','Matched10','Always10')]
            changes={}
            grouped={}
            for label,left,right in [('choice','Monthly','Matched10'),('mask','Matched10','Always10')]:
                delta,rows=attribution(block[left][1],block[right][1])
                changes[label]=delta
                grouped[label]=rows
                details.extend(dict(**meta,comparison=label,**r) for r in rows)
            assert changes['choice']['delta']+changes['mask']['delta']==m['net']-a['net']
            if phase=='later':
                assert block['Monthly']==block['Matched10']
                assert changes['mask']['target_only_count']==0 and changes['mask']['shared_count']==25
                assert changes['mask']['baseline_only_count']==11
                assert all(r['entry'][:7] in {'2026-02','2026-07'} for r in grouped['mask'] if r['match']=='baseline_only')
            else:
                assert block['Matched10']==block['Always10']
            carry_count=[]
            for pattern in patterns:
                case=o.simulate(phase,pattern,size,cost)
                cash_months=[m for m,r in zip(o.labels(phase)[1:],pattern) if not r]
                carried=[x for x in case[1] if month(x['observed']) in cash_months]
                assert not any(month(x['entry']) in cash_months for x in case[1])
                carry_count.append(len(carried))
            for label in o.labels(phase)[1:]:
                matched=[x for x in grouped['mask'] if x['decision'][:7]==label]
                skipped=[x for x in matched if x['match']=='baseline_only']
                common=[x for x in matched if x['match']=='shared']
                assert not any(x['match']=='target_only' for x in matched)
                settled=[x for x in grouped['mask'] if x['sale'][:7]==label]
                monthly_rows.append(dict(**meta,month=label,shared=len(common),
                    changed_size=sum(r['target_stake']!=r['baseline_stake'] for r in common),
                    common_net_change=sum(r['delta'] for r in common),
                    omitted=len(skipped),omitted_gross=-sum(r['gross_change'] for r in skipped),
                    omitted_costs=-sum(r['fees_change'] for r in skipped),
                    omitted_net=sum(r['baseline_net'] for r in skipped),
                    omitted_settled_later=sum(r['baseline_net'] for r in skipped if r['sale'][:7]!=label),
                    omitted_carry_count=sum(r['sale'][:7]!=label for r in skipped),
                    effect_by_decision=sum(r['delta'] for r in matched),effect_by_sale=sum(r['delta'] for r in settled)))
            omitted=[r for r in grouped['mask'] if r['match']=='baseline_only']
            by_contribution=[r['delta'] for r in grouped['mask']]
            peak=strongest(block['Monthly'][1])
            timing=changes['mask']['delta']
            scenarios.append(dict(**meta,monthly=m['net'],matched10=g['net'],always10=a['net'],
                 choice=changes['choice']['delta'],timing=timing,shared_count=changes['mask']['shared_count'],
                 changed_size=changes['mask']['shared_size_changes'],size_effect=changes['mask']['shared_delta'],
                 omitted_count=len(omitted),omitted_gross=-sum(r['gross_change'] for r in omitted),
                 avoided_costs=-sum(r['fees_change'] for r in omitted),
                 omitted_net=sum(r['baseline_net'] for r in omitted),
                 timing_without_best_change=timing-max([0]+by_contribution),
                 timing_without_worst_change=timing-min([0]+by_contribution),
                 later_cash_sale_patterns=sum(v>0 for v in carry_count),
                 actual_carry_into_cash=sum(r['role']==0 and r['sales']>0 for r in o.monthly(phase,policies['Matched10'],block['Matched10'])),
                 without_best=m['without_best'],without_asset=m['without_asset'],without_month=m['without_month']))
            if size=='Growth' and cost in ('standard','stress'):
                examples[phase+'/'+cost]=dict(largest=peak,
                     favorable_change=max(grouped['mask'],key=lambda r:r['delta']),
                     unfavorable_change=min(grouped['mask'],key=lambda r:r['delta']),
                     monthly=m['net'],always=a['net'],matched=g['net'],
                     picker_effect=changes['choice'],timing_effect=changes['mask'],
                     most_favorable_choice=max(grouped['choice'],key=lambda r:r['delta']),
                     least_favorable_choice=min(grouped['choice'],key=lambda r:r['delta']))
            if phase=='later' and size=='Growth':
                print(cost,'mask',changes['mask'],'strongest',peak)
    write_table('TradeDifferences.csv',details)
    write_table('Attribution.csv',scenarios)
    write_table('CalendarEffects.csv',monthly_rows)
    save('Counterexamples.json',dict(illustrative_only=True,units='integer microdollars',examples=examples,
                  sha256={s:digest(HERE/s) for s in ['timing.py','Independent.json','TradeDifferences.csv','Attribution.csv','CalendarEffects.csv']}))


if __name__=='__main__':
    check_runtime()
    effects()
