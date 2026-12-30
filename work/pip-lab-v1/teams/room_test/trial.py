"""Execute in order. No method edits or overwrites between phases."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import method as m
import synthetic
from fractions import Fraction
from collections import Counter
import json


def seal():
    m.environment()
    sources=m.manifest()
    m.save('Synthetic.json',synthetic.test())
    return m.save('Frozen.json',dict(inputs=sources,files={name:m.hash_file(m.HERE/name)
         for name in ('Plan.md','method.py','synthetic.py','Synthetic.json','trial.py')}))


def tally(paths):
    return {filed:sum(v[filed] for v in paths)
            for filed in ('original_sales','retained','undersized','unavailable','below')}


def admission(pin):
    m.need(seal()==pin,'wrong method seal')
    sources=m.manifest()
    masks,counts=m.masks_and_coverage(sources)
    summaries={}
    for phase in ('validation','later'):
        selected=[r for key,r in counts.items() if key.endswith('/'+phase)]
        observed=[r for r in selected if not r['unresolved']]
        summaries[phase]=dict(resolved=len(observed),unknown=len(selected)-len(observed),
                     known=tally(observed),including_prefixes=tally(selected),
                     missing_sale_decisions=dict(Counter(r['unresolved_decision'] for r in selected
                                                        if r['unresolved'])),
                     original_100=sum(r['original_sales']>=100 for r in observed),
                     retained_100=sum(r['retained']>=100 for r in observed))
    m.need(seal()==pin,'input changed during coverage')
    result=dict(freeze=pin,masks=m.save('Masks.json',masks),paths=counts,summary=summaries)
    return m.save('Coverage.json',result),result,masks


def summarize(rows):
    known=[x for x in rows if x['net'] is not None]
    active=[x for x in known if x['retained']]
    tested=[x for x in known if x['informative']]
    complete=[x for x in tested if x['full_history']]
    eligible=[x for x in known if x['retained_100']]
    def controls(values):
        return dict(count=len(values),beats={k:sum(v['beats'][k] is True for v in values)
                        for k in ('cash','original','hold_sol','usable','random','unstratified')},
                    ties_random=sum(v['timing_delta'][0]==0 for v in values),
                    positive_stress=sum(v['stress'] is not None and v['stress']>0 for v in values),
                    positive_without_best=sum(v['without_best']>0 for v in values),
                    window_pass=sum(v['window_pass'] for v in values))
    return dict(all_cases=len(rows),resolved=controls(known),active=controls(active),
                with_mixed_groups=controls(tested),mixed_with_complete_history=controls(complete),
                with_100_kept=controls(eligible),idle=len(known)-len(active),
                infeasible=sum(not x['affordable'] for x in rows),
                unresolved=sum(x['unresolved'] for x in rows),
                with_unavailable=sum(not x['full_history'] for x in rows),
                missing_stress_matches=sum(x['stress_unmatched'] for x in rows),
                with_missing_stress=sum(x['stress_unmatched']>0 for x in rows),
                groups=sum(x['groups'] for x in known),mixed=sum(x['mixed'] for x in known))


def score(pin,expected):
    coverage,report,masks=admission(pin)
    m.need(coverage==expected,'coverage changed')
    paths={}
    cells={}
    sources=m.manifest()
    for label,basket,hours,std,high in m.schedules(sources):
        m.calendar_check(std,hours)
        m.calendar_check(high,hours)
        paths[label]=m.score(std,high,masks[label],report['paths'][label])
        cell={}
        for row,kind in zip(std['trades'],masks[label][:std['n']],strict=True):
            if kind in ('retained','below'):
                record=cell.setdefault(m.decision_month(row[0])+'/'+row[1],
                                       dict(n=0,N=0,kept_net=0,total_net=0))
                record['N']+=1
                record['total_net']+=row[7]
                if kind=='retained':
                    record['n']+=1
                    record['kept_net']+=row[7]
        if paths[label]['net'] is not None:
            m.need(sum(v['kept_net'] for v in cell.values())==paths[label]['net'],'cells net')
            m.need(sum((Fraction(v['n']*v['total_net'],v['N']) for v in cell.values()),Fraction(0))
                   ==Fraction(*paths[label]['random']),'stratified net')
        cells[label]=cell
    joint={}
    for group in m.PERIODS:
        for rule in range(1,13):
            name=f'{group}/{rule:02d}'
            v,l=(paths[name+'/'+s] for s in ('validation','later'))
            joint[name]=dict(passes_without_sale_floor=v['window_pass'] and l['window_pass'],
                             eligible=v['window_pass'] and l['window_pass'] and l['retained_100'])
    summary={phase:summarize([r for k,r in paths.items() if k.endswith('/'+phase)])
             for phase in ('validation','later')}
    m.need(seal()==pin,'input changed during scoring')
    results=dict(coverage=expected,method=pin,unit='USD millionths',cells=m.save('Cells.json',cells),
                 paths=paths,summary=summary,joint=joint)
    return m.save('Results.json',results),summary


if __name__=='__main__':
    m.environment()
    args=sys.argv[1:]
    if args==['seal']:
        print(seal())
    elif len(args)==2 and args[0]=='coverage':
        h,out,_=admission(args[1])
        print(h,json.dumps(out['summary']))
    elif len(args)==3 and args[0]=='score':
        h,out=score(args[1],args[2])
        print(h,json.dumps(out))
    else:
        raise SystemExit('seal | coverage FREEZE | score FREEZE COVERAGE')
