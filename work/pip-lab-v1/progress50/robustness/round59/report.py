"""Reconcile all nine owner checks, the control and the shadow-ledger attributions."""
from collections import Counter
import csv
from importlib import import_module
import io
import json

from forward import CASH,D,PRIMARY,FOLLOW,POLICIES,SPANS,TRAIN,archive,prepare,record,net,exits,top


OWNERS=('critic','extension','drawdown','horizons','median_day','omit_jump','peer_drop','concentration','breadth')


def fmt(value):
    return format(value,'f') if isinstance(value,D) else value


def table(rows):
    buffer=io.StringIO(newline='')
    writer=csv.DictWriter(buffer,fieldnames=list(rows[0]),lineterminator='\n')
    writer.writeheader()
    for r in rows:
        writer.writerow({k:fmt(v) for k,v in r.items()})
    return buffer.getvalue().encode()


def signs(values):
    return ''.join('+' if v>0 else '-' if v<0 else '0' for v in values)


def verify(cases,paths):
    checks={}
    for name in OWNERS:
        mod=import_module(name+'.module')
        if name=='critic':
            checks[name]=mod.analyze()
        elif name=='extension':
            checks[name]=mod.analyze(cases)
            assert mod.check_paths(cases,paths)
        else:
            checks[name]=mod.analyze(cases,paths)
        if name!='breadth':
            assert set(checks[name])=={'|'.join(k) for k in cases}
    return checks


def compare(cases,paths,original,audits):
    results=[]; histories=[]; omissions=[]
    for key,old in cases.items():
        rule,feed,fee=key
        label='|'.join(key)
        meta=dict(cohort='primary' if rule in PRIMARY else 'followup',rule=rule,feed=feed,micro=fee)
        panel=paths[key]
        oracle={n:data[label] for n,data in audits.items() if n!='breadth'}
        for period,previous in TRAIN.items():
            lag=oracle['extension'][period]
            comp=oracle['concentration'][period]
            delta=oracle['peer_drop'][period]
            assert panel['blocked'][period]==lag['coin']==comp['leader']==original[key+(previous,)]['coin']
            assert D(lag['gain'])==D(original[key+(previous,)]['coin_net'])
            assert not lag['latest_exit'] or lag['latest_exit']<SPANS[period][0]
            assert top(exits(panel['skip'],previous))[0]==comp['retained_source_leader']
            assert comp['current_leader']==original[key+(period,)]['coin']
            assert D(delta['net_change'])==D(delta['loss_saved'])-D(delta['gain_forgone'])
            omissions.append(dict(**meta,block=period,source=previous,leader=lag['coin'],
                 prior_net=lag['gain'],prior_sales=lag['settled_n'],latest_exit=lag['latest_exit'],ties=lag['tie_n'],
                 retained_source_leader=comp['retained_source_leader'],source_skipped_n=comp['source_skipped_n'],
                 source_skipped_net=comp['source_skipped_net'],current_leader=comp['current_leader'],
                 leader_current_net=comp['lagged_net'],**delta))
        both={}
        for policy in POLICIES:
            rows=panel[policy]; current={}
            for b in 'BCDT':
                r=record(rows,b)
                for name in ('critic','drawdown','horizons','omit_jump','median_day'):
                    check=oracle[name][policy][b]
                    for field in check.keys()&r.keys():
                        v=r[field]
                        expected=check[field] if isinstance(v,str) else D(check[field])
                        assert v==expected,(name,label,policy,b,field,v,expected)
                day=oracle['median_day'][policy][b]
                carry=oracle['horizons'][policy][b]
                money=oracle['drawdown'][policy][b]
                best=oracle['omit_jump'][policy][b]
                assert not money['unsupported'] and not money['cap_changes']
                assert D(day['settled_close'])==r['end_cash']
                if b!='T' and policy=='control':
                    previous=original[key+(b,)]
                    for f in ('net','free_open','free_close','sales','buys','debits','credits'):
                        assert D(previous[f])==r[f]
                if policy=='skip':
                    d=oracle['peer_drop'][b]
                    control=both['control'][b]
                    assert r['sales']+d['skipped_sales']==control['sales']
                    assert r['buys']+d['skipped_buys']==control['buys']
                    assert r['net']-control['net']==D(d['net_change'])
                current[b]=r
                results.append(dict(**meta,path=policy,period=b,**r,positive_months=day['positive_months'],
                     empty_months=day['empty_months'],protected=carry['protected'],skipped_carry=carry['skipped_carry'],
                     carry_out=carry['carry_out'],min_free=money['min_free'],cap_changes=money['cap_changes'],
                     unsupported=money['unsupported'],best_entry=best['best'],best_ties=best['best_ties'],
                     eligible_best_entry=best['eligible_entry']))
            both[policy]=current
            total=current['T']
            for f in ('net','sales','buys','debits','credits','eligible_net'):
                assert sum(current[b][f] for b in 'BCD')==total[f]
            assert CASH+net(rows)==current['D']['end_cash']==total['end_cash']==total['settled_open']+total['net']
            assert total['free_close']==total['end_cash'] and not total['closing_debit']
            assert total['sales']==total['eligible_sales']+total['carry_in']
            assert total['training_carry_net']==total['inherited_net']
            assert total['settled_open']==D(original[key+('A',)]['settled_close'])
            assert total['free_open']==D(original[key+('A',)]['free_close'])
            histories.append(dict(**meta,path=policy,
                signs=signs(current[b]['net'] for b in 'BCD'),
                less_signs=signs(current[b]['less_sale'] for b in 'BCD'),
                cash_signs=signs(current[b]['free_close']-current[b]['free_open'] for b in 'BCD'),
                eligible_signs=signs(current[b]['eligible_net'] for b in 'BCD'),
                training_net=total['settled_open']-CASH,forward_sales=total['sales'],
                training_carry_net=total['training_carry_net'],forward_net=total['net'],less_sale=total['less_sale'],
                eligible_net=total['eligible_net'],eligible_less=total['eligible_less'],
                terminal=total['end_cash'],terminal_less=total['cash_less_sale'],
                change_vs_control=total['net']-both['control']['T']['net'],
                less_vs_control=total['less_sale']-both['control']['T']['less_sale']))
    return results,histories,omissions


def count(history):
    return dict(all_three=sum(r['signs']=='+++' for r in history),
        all_three_less=sum(r['less_signs']=='+++' for r in history),
        total_up=sum(r['forward_net']>0 for r in history),
        total_less_up=sum(r['less_sale']>0 for r in history),
        eligible_total_up=sum(r['eligible_net']>0 for r in history),
        eligible_total_less_up=sum(r['eligible_less']>0 for r in history),
        terminal_up=sum(r['terminal']>CASH for r in history),
        strictly_better=sum(r['change_vs_control']>0 for r in history))


def summary(cohort,results,histories,omissions,joint):
    settings=[r for r in histories if r['cohort']==cohort]
    periods=[r for r in results if r['cohort']==cohort and r['period']!='T']
    leaders=[r for r in omissions if r['cohort']==cohort]
    rules=PRIMARY if cohort=='primary' else FOLLOW
    data=dict(settings=len(settings)//2,leaders=Counter(r['leader'] or 'none' for r in leaders),
         source_affected=sum(r['source_skipped_n']>0 for r in leaders),
         changed_if_no_shadow=sum(r['leader']!=r['retained_source_leader'] for r in leaders),
         same_profitable_leader=sum(bool(r['leader']) and r['leader']==r['current_leader'] for r in leaders),
         lagged_lost=sum(D(r['leader_current_net'])<0 for r in leaders),
         skipped_buys=sum(r['skipped_buys'] for r in leaders),
         skipped_sales=sum(r['skipped_sales'] for r in leaders),
         skipped_gain_count=sum(r['removed_wins'] for r in leaders),
         skipped_loss_count=sum(r['removed_losses'] for r in leaders),rules={})
    for rule in rules:
        data['rules'][rule]={}
        for q in POLICIES:
            h=[r for r in settings if r['rule']==rule and r['path']==q]
            assert len(h)==4
            measured=count(h)
            assert all(joint[rule][q][k]==v for k,v in measured.items())
            data['rules'][rule][q]=measured
    for q in POLICIES:
        h=[r for r in settings if r['path']==q]
        p=[r for r in periods if r['path']==q]
        assert len(h)==4*len(rules) and len(p)==3*len(h)
        data[q]=dict(**count(h),terminal_less_up=sum(r['terminal_less']>CASH for r in h),
           full_up_without_forward_gain=sum(r['terminal']>CASH and r['forward_net']<=0 for r in h),
           forward_sales=sum(r['forward_sales'] for r in h),
           forward_gain_count=Counter(r['signs'].count('+') for r in h),
           strict_losses=sum(r['forward_net']<0 for r in h),
           less_better=sum(r['less_vs_control']>0 for r in h),no_sale_blocks=sum(not r['sales'] for r in p),
           protected=sum(r['protected'] for r in p),skipped_carry=sum(r['skipped_carry'] for r in p),
           by_charge={fee:count([r for r in h if r['micro']==fee]) for fee in ('0','200')},
           blocks={b:{name:sum(r[name]>0 for r in p if r['period']==b)
                      for name in ('net','less_sale','eligible_net','eligible_less')} for b in 'BCD'})
    return data


def evaluate():
    cases,reference=archive()
    paths=prepare(cases,reference)
    checked=verify(cases,paths)
    results,histories,omissions=compare(cases,paths,reference,checked)
    report={cohort:summary(cohort,results,histories,omissions,checked['breadth'])
            for cohort in ('primary','followup')}
    report.update(study='PIP-424',reference='PIP-418',new_prices=0,independent_evidence=0,
                  comparisons=len(results),cap_changes=0,unsupported=0)
    return {'Blocks.csv':table(results),'Histories.csv':table(histories),'Leaders.csv':table(omissions),
            'Result.json':(json.dumps(report,sort_keys=True,indent=2)+'\n').encode()}

