"""Retrospective reconciliation of peak shortfalls and the lead's fee attribution."""
import sys
import json
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from reconcile import read, rows, ratios, dates, op, schedule, ledger, compare, digest, LAB

result={}
prior=read('Audit.json')
effects=rows('FeeEffects.csv')
assert len(effects)==24
for rule,ratio in ratios.items():
    cf=prior[rule]['cost_decomposition']
    standard=schedule('standard',rule,1)
    stressed=schedule('stress',rule,1)
    repriced=[]
    result[rule]={}
    for a,b,row in zip(standard,stressed,[x for x in effects if x['rule']==rule],strict=True):
        assert a['entry']==b['entry']
        p=ledger(op[a['entry']],a['px'],'stress')['net']
        repriced.append(p)
        compare(row,entry_date=dates[a['entry']],standard_exit=dates[a['exit']],
                stress_exit=dates[b['exit']],standard_net=a['net'],stress_on_standard_exit=p,
                actual_stress_net=b['net'],fee_effect=p-a['net'],exit_change_effect=b['net']-p)
    std=sum(x['net'] for x in standard)
    stress=sum(x['net'] for x in stressed)
    compare(cf,standard_net=std,stress_on_standard_exit=sum(repriced),actual_stress_net=stress,
            dates_changed=sum(x['exit']!=y['exit'] for x,y in zip(standard,stressed)),
            fee_effect=sum(repriced)-std,exit_change_effect=stress-sum(repriced))
    for case,trades in [('standard',standard),('stress',stressed)]:
        base=schedule(case,'sma',1)
        highest=max(range(len(base)),key=lambda j:base[j]['net'])
        changes=[a['net']-b['net'] for a,b in zip(trades,base,strict=True)]
        assert changes[highest]==min(changes)
        visits=[t for t in trades if t['reason']=='protect']
        nominal=[ratio*max(t['gains'].values()) for t in visits]
        marks=[t['gains'][t['request']] for t in visits]
        diffs=[t['net']-m for t,m in zip(visits,marks,strict=True)]
        assert all(t['exit']==t['request']+1 for t in visits)
        assert all(x<y for x,y in zip(marks,nominal,strict=True))
        assert all(t['net']<y for t,y in zip(visits,nominal,strict=True))
        compare(prior[rule][case],below_requested_fraction=len(visits),
                best_base_entry=dates[base[highest]['entry']],
                candidate_net_excluding_best_base_entry=sum(t['net'] for i,t in enumerate(trades) if i!=highest),
                earned_on_base_losers=sum(d for d,t in zip(changes,base) if t['net']<0),
                earned_on_base_winners=sum(d for d,t in zip(changes,base) if t['net']>0),
                effect_on_best_base_lot=changes[highest],
                losses_flipped=sum(t['net']<0<u['net'] for t,u in zip(base,trades)),
                protection_exits=len(visits),protection_exits_losing=sum(t['net']<0 for t in visits),
                relative_excluding_best_base_entry=sum(changes)-changes[highest])
        result[rule][case]=dict(exits=len(visits),below_target_at_close=len(visits),
                               below_target_at_open=len(visits),net_change_from_close_to_open=diffs,
                               already_negative=sum(x<0 for x in marks))
out=dict(units='integer microdollars, adjacent opens in chronological order',
         next_open=result,matched_fee_rows=len(effects),matched_lead_audit=True,
         sha256={name:digest(LAB/name) for name in ['critic/bridge.py','critic/Audit.json',
                                                    'FeeEffects.csv','Audit.json']})
target=HERE/'Bridge.json'
blob=json.dumps(out,indent=2)+'\n'
if target.exists():
    assert target.read_text(encoding='utf-8')==blob
else:
    target.write_text(blob,encoding='utf-8',newline='\n')
print(result)
