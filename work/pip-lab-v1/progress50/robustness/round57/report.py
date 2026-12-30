"""Reconcile fixed PIP-418 records and assemble three read-only outputs."""
from collections import Counter
import csv
from importlib import import_module
import io
import json
from ledger import BLOCKS,CASH,CELLS,D,FEEDS,FOLLOW,PRIMARY,RULES,blocks,inputs,leader

OWNERS=('critic','breadth','concentration','drawdown','extension','horizons','median_day','omit_jump','peer_drop')


def fmt(x):
    return format(x,'f') if isinstance(x,D) else x


def table(rows):
    buffer=io.StringIO(newline='')
    writer=csv.DictWriter(buffer,fieldnames=list(rows[0]),lineterminator='\n')
    writer.writeheader()
    for row in rows:
        writer.writerow({k:fmt(v) for k,v in row.items()})
    return buffer.getvalue().encode()


def sign(x):
    return '+' if x>0 else '-' if x<0 else '0'


def reconcile(cases,accounts):
    audits={}
    for owner in OWNERS:
        check=import_module(owner+'.module').analyze
        values=check() if owner=='critic' else check(cases)
        if owner!='breadth':
            assert set(values)=={'|'.join(k) for k in CELLS}
            assert all(set(v)==set(BLOCKS) for v in values.values())
        audits[owner]=values
    rows=[]; histories=[]
    for k,lots in cases.items():
        rule,feed,fee=k
        group='primary' if rule in PRIMARY else 'followup'
        key='|'.join(k)
        tags=dict(cohort=group,rule=rule,feed=feed,micro=fee)
        full=leader(lots)[0]
        account=accounts[k]
        history=[]
        for block,r in blocks(lots):
            checks={name:proof[key][block] for name,proof in audits.items() if name!='breadth'}
            for name,rec in checks.items():
                for f in rec.keys()&r.keys():
                    x=rec[f] if isinstance(r[f],str) else D(rec[f])
                    assert r[f]==x,(key,block,name,f,r[f],x)
            cover=checks['extension']
            assert cover['missing']==0 and cover['sold']==r['sales']
            assert cover['held_in']==r['carry_in'] and cover['held_out']==r['carry_out']
            assert cover['buy_decisions']+r['unpaid_in']-r['unpaid_out']==r['buys']
            calendar=checks['median_day']
            assert calendar['prior_checked']
            coins=checks['concentration']
            assert sum(map(D,coins['by_coin'].values()))==r['net']
            assert coins['coin_sales']+r['retained_sales']==r['sales']
            prior=checks['peer_drop']
            assert prior['full_coin']==full and prior['local_coin']==r['coin']
            fixed=r['net']-D(coins['by_coin'].get(full,'0'))
            assert fixed==D(prior['fixed_residual'])>=D(prior['local_residual'])==r['residual']
            cost=checks['omit_jump']
            assert r['gross']-r['net']==D(cost['cost'])>=0
            assert r['retained_gross']-r['residual']==D(cost['retained_cost'])>=0
            assert D(cost['retained_net'])==r['residual']
            start,end=BLOCKS[block]
            item=dict(**tags,block=block,start=start[:10],end_exclusive=end[:10],
                reviews=cover['reviews'],nominations=cover['nominations'],missing=cover['missing'],
                **r,min_free=D(checks['drawdown']['min_free']),cost=D(cost['cost']),
                retained_cost=D(cost['retained_cost']),retained_wins=cost['retained_wins'],
                retained_losses=cost['retained_losses'],tie_n=coins['tie_n'],
                positive_coins=coins['up_coins'],positive_months=calendar['positive_months'],
                empty_months=calendar['empty_months'],full_coin=full,fixed_residual=fixed,
                full_coin_net=D(prior['full_coin_net']),switched=prior['switched'],
                signed_coins=' '.join(f'{c}={D(v):f}' for c,v in sorted(coins['by_coin'].items())))
            rows.append(item);history.append(item)
        sums=lambda field:sum(r[field] for r in history)
        assert sums('sales')==sums('buys')==len(lots)
        assert sums('debits')==sum(D(r['debit']) for r in lots)
        assert sums('credits')==sum(D(r['credit']) for r in lots)
        assert sums('net')==sums('free_change')==D(account['cash'])-CASH
        assert sums('fixed_residual')==D(account['no_asset'])-CASH
        assert sums('residual')==sums('net')-sums('coin_net')
        assert sums('retained_gross')-sums('retained_cost')==sums('residual')
        signs=lambda field:''.join(sign(r[field]) for r in history)
        independent=audits['breadth'][rule]['settings'][feed+'|'+fee]
        assert independent['best']==[r['coin'] for r in history]
        assert independent['raw_signs']==signs('net') and independent['residual_signs']==signs('residual')
        histories.append(dict(**tags,sales=len(lots),raw_signs=signs('net'),free_signs=signs('free_change'),
            residual_signs=signs('residual'),gross_residual_signs=signs('retained_gross'),
            raw_gains=signs('net').count('+'),residual_gains=signs('residual').count('+'),
            residual_losses=signs('residual').count('-'),loss_streak=independent['residual_loss_streak'],
            top_by_block=' '.join(r['coin'] or '-' for r in history),
            actual_close=history[-1]['settled_close'],residual_close=history[-1]['residual_close'],
            fixed_close=CASH+sums('fixed_residual'),residual_gross=sums('retained_gross'),
            residual_cost=sums('retained_cost'),residual=sums('residual'),debits=sums('debits'),
            credits=sums('credits'),turnover=sums('turnover'),
            min_free=min(r['min_free'] for r in history),carry_count=sums('carry_in')))
    return rows,histories,audits['breadth']


def stats(group,rows,histories,joint):
    rules=PRIMARY if group=='primary' else FOLLOW
    settings=[h for h in histories if h['rule'] in rules]
    selected=[r for r in rows if r['rule'] in rules]
    by_rule={}
    for rule in rules:
        result=joint[rule]
        rr=[r for r in selected if r['rule']==rule]
        assert all(sum(r['block']==b for r in rr)==4 for b in BLOCKS)
        for name,metric in (('raw','net'),('residual','residual')):
            agree=[b for b in BLOCKS if all(r[metric]>0 for r in rr if r['block']==b)]
            assert result[name+'_joint']==agree
        by_rule[rule]={k:v for k,v in result.items() if k!='settings'}
    def tally(subset):
        return dict(cases=len(subset),sales=sum(r['sales'] for r in subset),
            positive_before=sum(r['net']>0 for r in subset),
            positive_after=sum(r['residual']>0 for r in subset),
            flat_after=sum(r['residual']==0 for r in subset),
            losses_after=sum(r['residual']<0 for r in subset),
            no_sales=sum(not r['sales'] for r in subset),
            no_retained_sales=sum(not r['retained_sales'] for r in subset),
            gross_positive_after=sum(r['retained_gross']>0 for r in subset),
            costs_erased=sum(r['retained_gross']>0>=r['residual'] for r in subset),
            fixed_positive=sum(r['fixed_residual']>0 for r in subset),
            leader_changed=sum(r['switched'] for r in subset),
            leaders=Counter(r['coin'] or 'none' for r in subset),
            tied_leaders=sum(r['tie_n']>1 for r in subset),
            cash_only_positive=sum(r['free_change']>0>=r['net'] for r in subset),
            realized_only_positive=sum(r['net']>0>=r['free_change'] for r in subset),
            paid_in=sum(r['carry_in'] for r in subset),unpaid_in=sum(r['unpaid_in'] for r in subset))
    fields=('net','residual','free_change')
    summary=dict(settings=len(settings),reviews=sum(r['reviews'] for r in selected),
        sales=sum(r['sales'] for r in selected),above_cash=sum(h['actual_close']>CASH for h in settings),
        residual_above_cash=sum(h['residual_close']>CASH for h in settings),
        residual_endpoint_bounds=[fmt(op(h['residual_close'] for h in settings)) for op in (min,max)],
        signs_by_block={b:tally([r for r in selected if r['block']==b]) for b in BLOCKS},
        all_blocks=tally(selected),fee_flips=sum(v['fee_flips'] for v in by_rule.values()),rules=by_rule,
        counts_by_positive_blocks={field:{str(n):sum(h[col].count('+')==n for h in settings) for n in range(5)}
         for field,col in zip(fields,('raw_signs','residual_signs','free_signs'))})
    summary['by_fee']={fee:tally([r for r in selected if r['micro']==fee]) for fee in ('0','200')}
    return summary


def evaluate():
    cases,accounts=inputs()
    rows,histories,joint=reconcile(cases,accounts)
    summary={name:stats(name,rows,histories,joint) for name in ('primary','followup')}
    summary.update(study='PIP-418',new_marks=0,new_accounts=0,new_independent_sales=0,
                   windows='full only',unresolved=0,prior_checked=len(rows))
    return {'Blocks.csv':table(rows),'Histories.csv':table(histories),
            'Result.json':(json.dumps(summary,indent=2,sort_keys=True)+'\n').encode()}

