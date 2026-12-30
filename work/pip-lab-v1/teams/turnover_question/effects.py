"""Decompose matched changes without assigning a value to an unresolved purchase."""
from collections import Counter
from datetime import datetime,UTC
from pathlib import Path
import hashlib,json,runpy

HERE=Path(__file__).resolve().parent
PIN='efc8768f59630d3b9ac92417afaa6346e10286ccbc131d907054b1ec13b1ddf9'
runner=runpy.run_path(str(HERE/'score.py'))
core=runner['sealed']()
check=core['check']


def day(x):
    return datetime.fromtimestamp(x,UTC).strftime('%Y-%m-%d %H:%M UTC')


def rows(p,cut):
    paired=zip(p['trades'],p['gross_by_sale'],strict=True)
    out={}
    cash=8_000_000
    last=-1
    for t,gross in paired:
        d,s,entry,exit,why,stake,ratio,net,after=t
        check(stake==core['position'](cash,p['fee']) and last<d and entry==d+3600 and
              entry<=exit<=entry+24*3600 and why==p['actions'][str(d)],'chronology or funds')
        check((why=='time')==(exit==entry+86400),'stop window')
        check(0<ratio and (why!='stop' or ratio<=.85),'sale ratio')
        cash+=net
        check(cash==after and gross-net>=2*p['fee'],'account bridge')
        last=exit
        if cut is None or exit<cut:
            out[d]=(t,gross)
    check(cash-8_000_000==p['closed_net'],'closed ledger')
    if p['unresolved'] is not None:
        u=p['unresolved']
        check(last<u['decision'] and u['size']==core['position'](cash,p['fee']) and u['entry']==u['decision']+3600
              and u['entry']<u['unknown']<=u['entry']+86400 and p['net'] is None and p['final_without_best'] is None,'pending open')
        cash-=u['size']+p['fee']
    else:
        check(p['net']==p['closed_net'],'resolved path')
    check(cash==p['free_cash']>=0,'unsettled cash')
    return out


def measure(xs):
    rows=list(xs)
    net=sum(t[7] for t,g in rows)
    gross=sum(g for t,g in rows)
    return {'n':len(rows),'gross':gross,'costs':gross-net,'net':net,'principal':sum(t[5] for t,g in rows)}


def sample(row):
    t,gross=row
    return {'asset':t[1],'decision':day(t[0]),'entry':day(t[2]),'exit':day(t[3]),'why':t[4],'stake':t[5],'gross':gross,'net':t[7]}


def bridge(x,y):
    return {'price_change':y['gross']-x['gross'],'cost_saved':x['costs']-y['costs'],'net_change':y['net']-x['net']}


def assignment(z):
    t=z['trades']
    best=max(t,key=lambda x:x[7]) if t else None
    return {**{k:z[k] for k in ['audit','n','net','closed_net','gross','fees','fixed','variable','rounded_drift','hold_sol',
                                  'without_best','final_without_best','unresolved','free_cash','unsettled_buy_debit','not_reached','vetoes','wins']},
            'best_net':best[7] if best else None,'best_at':day(best[0]) if best else None,
            'over_sol':None if z['net'] is None or z['hold_sol'] is None else z['net']-z['hold_sol']}


def compare(x,y):
    check(x['hold_sol']==y['hold_sol'] and x['fee']==y['fee'] and not x['vetoes'],'controls')
    cut=min((p['unresolved']['unknown'] for p in (x,y) if p['unresolved']),default=None)
    a,b=rows(x,cut),rows(y,cut)
    shared=sorted(a.keys() & b.keys())
    lost=sorted(a.keys()-b.keys())
    gained=sorted(b.keys()-a.keys())
    for d in shared:
        check(a[d][0][:5]==b[d][0][:5] and a[d][0][6]==b[d][0][6],'shared execution differs')
    only_veto=[d for d in lost if y['actions'].get(str(d))=='veto']
    displaced=[d for d in lost if d not in only_veto]
    veto_triggers=Counter(x['actions'].get(d,'beyond_halt') for d,r in y['actions'].items() if r=='veto')
    first_gain=next((d for d in only_veto if a[d][0][7]>0),None)
    first_loss=next((d for d in only_veto if a[d][0][7]<0),None)
    aa=measure(a.values())
    bb=measure(b.values())
    delta=bridge(aa,bb)
    fixed=(aa['n']-bb['n'])*2*x['fee']
    shared_diff=bridge(measure(a[d] for d in shared),measure(b[d] for d in shared))
    vetoed=measure(a[d] for d in only_veto)
    moved=measure(a[d] for d in displaced)
    new=measure(b[d] for d in gained)
    check(delta['net_change']==delta['price_change']+delta['cost_saved'],'net attribution')
    check(delta['net_change']==new['net']-vetoed['net']-moved['net']+shared_diff['net_change'],'changes attribution')
    check(len(a)==x['n'] and len(b)==y['n'],'unequal prior horizons require explicit prefix')
    complete=cut is None
    removal=y['final_without_best']-x['net'] if complete and y['final_without_best'] is not None else None
    return {'base':assignment(x),'challenge':assignment(y),'cut_exclusive':day(cut) if cut else None,
            'n_common':len(shared),'n_changed_size':sum(a[d][0][5]!=b[d][0][5] for d in shared),
            'base_only_due_to_veto':vetoed,'base_only_due_to_other':moved,'challenge_only':new,
            'baseline_at_veto':veto_triggers,
            'lost_other_reasons':Counter(y['actions'].get(str(d),'beyond_halt') for d in displaced),
            'new_reasons':Counter(x['actions'].get(str(d),'beyond_halt') for d in gained),
            'vetoed_winners':sum(a[d][0][7]>0 for d in only_veto),
            'first_profitable_direct_skip':sample(a[first_gain]) if first_gain is not None else None,
            'first_losing_direct_skip':sample(a[first_loss]) if first_loss is not None else None,
            'shared_difference':shared_diff,'closed_comparison':{**delta,'fixed_saved':fixed,'proportional_saved':delta['cost_saved']-fixed},
            'full_net_difference':delta['net_change'] if complete else None,
            'challenge_without_best_minus_full_base':removal,
            'eligibility':('unresolved' if not complete else 'under_100' if min(len(a),len(b))<100 else 'sufficient'),
            'positive_cash':None if not complete else y['net']>0,
            'beats_sol':None if not complete or y['hold_sol'] is None else y['net']>y['hold_sol'],
            'beats_base':None if not complete else y['net']>x['net'],
            'beats_base_and_cash_without_best':None if removal is None else min(removal,y['final_without_best'])>0}


def main():
    raw=(HERE/'Results.json').read_bytes()
    check(hashlib.sha256(raw).hexdigest()==PIN,'results differ')
    doc=json.loads(raw)
    check(doc['seal']==runner['SEAL'],'seal')
    paths=doc['paths']
    pairs={key[:-5]:compare(x,paths[key[:-5]+'/challenge']) for key,x in paths.items() if key.endswith('/base')}
    grid=(HERE/'Rankings.jsonl').read_bytes()
    check(core['digest'](grid)==json.loads((HERE/'Baseline.json').read_bytes())['ranking_sha256'],'ranking changed')
    weak=Counter()
    for line in grid.splitlines():
        g,t,missing,rank=json.loads(line)
        if rank:
            weak['ranked']+=1
            if rank[0][2]*4<rank[0][3]:
                weak['weak']+=1
    check(len(pairs)==8,'pairs')
    receipt={'seal':runner['SEAL'],'results':PIN,'pairs':pairs,'all_grid_including_noneligible':weak,
             'sales':sum(x['n'] for x in paths.values()),'unresolved':sum(x['net'] is None for x in paths.values()),
             'completed_pairs':sum(p['full_net_difference'] is not None for p in pairs.values()),
             'positive_pairs':sum(p['beats_base'] is True for p in pairs.values()),
             'positive_accounts':sum(p['positive_cash'] is True for p in pairs.values())}
    print('Effects.json',core['immutable']('Effects.json',core['encode'](receipt)))
    print('ranked',weak)
    for key,p in pairs.items():
        print(key,p['eligibility'],p['closed_comparison'],p['challenge_without_best_minus_full_base'])
        if key.endswith('/standard'):
            print('common',p['n_common'],'skips',p['base_only_due_to_veto'],'displaced',p['base_only_due_to_other'],'new',p['challenge_only'])
            print('veto cycles',p['baseline_at_veto'],'reasons',p['lost_other_reasons'],p['new_reasons'],'skipped profits',p['vetoed_winners'])
            print(p['first_profitable_direct_skip'],p['cut_exclusive'])


if __name__=='__main__':
    main()
