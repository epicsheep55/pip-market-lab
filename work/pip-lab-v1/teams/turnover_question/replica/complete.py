"""Extend the locked comparison to the remaining path fields after publication."""
from compute import *
from fractions import Fraction

def check(record):
    freeze=require_seal()
    prior_report=read(HERE/'Comparison.json')
    equal(digest(prior_report),'f4412c8dc66157cbb5eb1f8d48732729a372f81ab234cba8fb4d33003bb4663c','comparison')
    receipt=json.loads(prior_report)
    equal(digest(read(HERE/'Independent.json')),receipt['independent'],'independent')
    source=read(HERE.parent/'Results.json')
    equal(digest(source),receipt['lead'],'lead data')
    published=json.loads(source)
    original=json.loads(read(HERE/'Paths.json'))['paths']
    seal=json.loads(read(HERE/'Freeze.json'))['external']['Seal.json']
    equal(published['seal'],seal,'lead design')
    counts=Counter()
    tapes={s:Tape(s) for s in DATES}
    guards={}
    for group,tape in tapes.items():
        for phase,(left,right) in zip(('validation','later'),zip(DATES[group],DATES[group][1:])):
            a,b=tape.h(left),tape.h(right)
            for h in range(a,b,6):
                # Rebuild from only the preceding hours, including decisions with no original pick.
                slim={k:tuple(series[h-168:h] for series in v) for k,v in tape.bars.items()}
                equal(ranking(slim,168),tape.signals[h],'trailing window only')
                counts['prefix_grids']+=1
                counts['missing_asset_histories']+=len(tape.bars)-len(tape.signals[h].ready)
                counts['quorum_failures']+=int(len(tape.signals[h].ready)<4)
                counts['one_or_more_missing']+=int(len(tape.signals[h].ready)<7)
            guards[group+'/'+phase]=dict(all_decision_and_later_bars_replaced=(b-a)//6,changes=0,forbidden_reads=0)
    equal(guards,published['mutation'],'prefix and postdecision independence')
    full={}
    for key,r in original.items():
        group,phase,cost,side=key.split('/')
        tape=tapes[group]
        a,b=map(tape.h,(r['start'],r['end']))
        result,states,detail=replay(tape,a,b,COSTS[cost],side=='challenge')
        actions={str(x[0]):x[4] for x in result['trades']}
        translate=dict(held='overlap',late='window_end',reject='veto',small='too_small',unpriced='unpriced',no_entry='no_entry')
        for t,s in states.items():
            if s in translate:actions[str(tape.t(t))]=translate[s]
        counts['actions']+=len(actions)
        equal(len(actions),r['audit']['signals'],'signal accounting')
        locked=(r['unresolved']['size']+r['fee']) if r['unresolved'] else 0
        add=dict(actions=actions,final_without_best=(r['without_best'] if not locked else None),
                 free_cash=SEED+r['closed_net']-locked,gross_by_sale=[q[0] for q in detail],
                 not_reached=(b-a)//6-len(states),principal=sum(e[5] for e in r['trades']),
                 rounded_drift=r['cost_total']-r['fees'],unsettled_buy_debit=locked,variable=r['fees']-r['fixed'])
        full[key]=r|add
        for field,expected in full[key].items():
            equal(encode(published['paths'][key][field]),encode(expected),(key,field))
            counts['path_fields']+=1
        counts['sales']+=len(r['trades'])
    expected=dict(seal=seal,paths=full,mutation=guards)
    equal(encode(expected),encode(published),'entire result object')
    summary=dict(independent=receipt['independent'],lead=receipt['lead'],complete_match=True,counts=dict(counts),
                 normalized_sha256=digest(encode(expected)),comparator=digest(read(HERE/'complete.py')),freeze=freeze,
                 independent_timing_test='Remove D and every future bar, reassess original selection and turnover from completed history.',
                 eligible_for_execution=False)
    print(publish('Complete.json',encode(summary),record),summary)

if __name__=='__main__':check(sys.argv[1:]==['record'])

