"""Challenge only synthetic observations and in-memory summaries."""
from collections import Counter
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
import json
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from thresholds import HERE,SOURCE,LAB,bound,r,sha,keep
sys.path.insert(0,str(LAB/'screen_size'))
import prices


class Guard:
    VETOES={0,1}


def row(number,asset,at,offer,status,decision='skip',clean=True,venue='pumpswap'):
    votes={'skip':set(range(6)),'missing_veto':set(range(1,11)),'risk':set(range(7)),
           'approved':set(range(10))}[decision]
    raw=offer if r.ticket(offer) else 620000
    lot=dict(entry=raw,price=Decimal(1),par=status=='unbound',proceeds=raw)
    return dict(pool=(number,0,asset,venue,0),at=at,approved=decision=='approved',yes=votes,
                denomination=asset,clean=clean,proposed=offer,quote_kind=status,
                lot=lot if status in ('bound','unbound','conflict','unsupported') else None)


def fixtures():
    examples=(
        row(1,'direct',1,420000,'missing','missing_veto'),
        row(1,'direct',2,420001,'conflict','risk'),
        row(1,'direct',3,620000,'unavailable','approved'),
        row(1,'direct',4,820000,'bound','approved'),
        row(1,'direct',5,620000,'bound','approved'),
        row(2,'wrapped',1,None,'invalid','approved'),
        row(2,'wrapped',2,700000,'unbound','approved',False),
        row(2,'wrapped',2,620000,'bound','approved'),
        row(2,'wrapped',3,620000,'bound','approved'),
        row(3,'other',1,820001,'unsupported','approved'),
        row(4,'direct',2,False,'unavailable','approved',venue='unknown'),
        row(5,'wrapped',3,620000,'bound','risk',False),
        row(5,'wrapped',4,820000,'bound'),
        row(6,'direct',1,700001,'unbound','approved'),
        row(7,'direct',1,620000,'bound'),
        row(8,'wrapped',1,420000,'bound','missing_veto'),
        row(9,'direct',1,None,'invalid'))
    visits={}
    for event in examples:
        visits.setdefault(event['pool'],[]).append(event)
    return visits


def independent(visits):
    """Choose each group separately by filtering its eligible sequence."""
    out={}
    for g in r.GROUPS:
        out[g]={k:dict(n=0,recorded={},plans={}) for k in r.KINDS}
        for pool,seq in visits.items():
            which=('elsewhere' if pool[3]!='pumpswap' else 'usdc' if pool[2]=='direct' else pool[2])
            if g in ('approved','all_approvals'):
                selected=[x for x in seq if x['approved']]
            elif g=='risk':
                selected=[x for x in seq if not Guard.VETOES.difference(x['yes']) and len(x['yes'])>6]
            elif g=='quoted':
                selected=[x for x in seq if x['quote_kind'] in r.QUOTES and x['lot'] is not None]
            else:
                selected=seq
            for event in selected if g=='all_approvals' else selected[:1]:
                group=out[g][which]
                group['n']+=1
                target=event['proposed']
                tier=('p'+str(target) if r.ticket(target) else 'unknown')
                reason=event['quote_kind'] if event['clean'] else 'history'
                if any(x is not event and x['at']==event['at'] for x in seq):
                    reason='tie'
                for field,category in [('recorded',reason),('plans',tier)]:
                    d=group[field]
                    d[category]=d.get(category,0)+1
    return out


def check_plain(data):
    if type(data) is dict:
        for v in data.values():
            check_plain(v)
    else:
        r.need(type(data) is int,'only plain dictionaries and integers')


def test_data(visits):
    fixture=bound.sample(visits,Guard.VETOES)
    parent=prices.count_groups(Guard,visits,0,20,{})
    projected=bound.project(fixture)
    check_plain(fixture)
    check_plain(projected)
    r.need(fixture==independent(visits),'group selections')
    bound.matches(fixture,parent)
    r.verify_parent(fixture,parent)
    r.verify(fixture,projected)
    r.verify(json.loads(json.dumps(fixture)),json.loads(json.dumps(projected)))
    return fixture,parent,projected


def challenge():
    visits=fixtures()
    a,b,c=test_data(visits)
    empty,_,_=test_data({})
    r.need(a['approved']['usdc']['recorded']=={'unavailable':1,'unbound':1},'first qualifying approval')
    r.need(a['risk']['usdc']['recorded']=={'conflict':1,'unbound':1},'veto and risk')
    r.need(a['quoted']['wrapped']['recorded']=={'tie':1,'history':1,'bound':1},'tied priority')
    r.need(a['all_approvals']['wrapped']['recorded']['tie']==2,'repeated approval')
    r.need(a['first']['elsewhere']['plans']=={'unknown':1},'bool plan')
    r.need(a['first']['other']['plans']=={'unknown':1},'range')
    totals={g:sum(v['n'] for v in a[g].values()) for g in r.GROUPS}
    r.need(totals==dict(first=9,approved=5,risk=6,quoted=6,all_approvals=10),'group denominators')
    r.need(sum(totals.values())>b['scan']['rows']==17,'overlap')
    single,_,_=test_data({pool:seq for pool,seq in visits.items() if pool[0]==6})
    r.need(all(single[g]['usdc']['n']==1 for g in r.GROUPS),'one event in all groups')
    both=bound.merge([a,a])
    check_plain(both)
    doubled=bound.project(both)
    r.verify_rollup([(1,a),(4,a)],both,doubled)
    r.verify_rollup([(0,empty),(1,a)],a,c)
    r.need(sum(both['first'][k]['n'] for k in r.KINDS)==18,'pool periods')
    caught=[]
    def rejected(label,call):
        try:
            call()
        except ValueError:
            caught.append(label)
            return
        raise ValueError('challenge accepted '+label)
    rejected('same_index_twice',lambda:r.verify_rollup([(0,a),(0,a)],both,doubled))
    rejected('wrong_total',lambda:r.verify_rollup([(0,a)],both,doubled))
    rejected('period_out_of_range',lambda:r.verify_rollup([(10,a)],a,c))
    rejected('missing_periods',lambda:r.verify_rollup([],a,c))
    rejected('no_input',lambda:r.verify(None,None))
    rejected('unsorted',lambda:bound.sample({p:seq[::-1] for p,seq in visits.items()},Guard.VETOES))
    one=dict(next(iter(visits.values()))[0])
    rejected('wrong_pool',lambda:bound.sample({('bad',):[one]},Guard.VETOES))
    for label,mutate in [
        ('missing_group',lambda x:x.pop('approved')),
        ('extra_venue',lambda x:x['approved'].update(new={})),
        ('malformed_shape',lambda x:x['risk'].update(wrapped=[])),
        ('false_count',lambda x:x['first']['other'].update(n=True)),
        ('fractional_count',lambda x:x['first']['usdc'].update(n=4.0)),
        ('zero_count',lambda x:x['first']['wrapped']['plans'].update(p720000=0)),
        ('negative',lambda x:x['first']['other']['plans'].update(unknown=-1)),
        ('unicode_plan',lambda x:x['first']['other'].update(plans={'p\uff14\uff12\uff10\uff10\uff10\uff10':1})),
        ('low_plan',lambda x:x['first']['other'].update(plans={'p419999':1})),
        ('high_plan',lambda x:x['first']['other'].update(plans={'p820001':1})),
        ('bad_reason',lambda x:x['first']['other'].update(recorded={'repaired':1})),
        ('partial_denominator',lambda x:x['first']['usdc']['recorded'].clear()),
        ('hostile_approval_replacement',lambda x:x['approved']['wrapped'].update(plans={'p654321':1})),
        ('removed_repeats',lambda x:x['all_approvals'].update(wrapped=deepcopy(empty['first']['wrapped']))),
        ('approved_without_risk',lambda x:x['risk'].update(usdc=deepcopy(empty['first']['usdc']))),
        ('quote_without_price',lambda x:x['quoted']['usdc'].update(recorded={'missing':3})),
        ('unsupported_quote',lambda x:x['quoted'].update(other=dict(n=1,plans={'unknown':1},recorded={'tie':1}))),
    ]:
        changed=deepcopy(a)
        mutate(changed)
        rejected(label,lambda:r.verify(changed,c))
    k='s60_w170_n2_t0'
    for label,mutate in [
        ('lost_scenario',lambda z:z.pop(k)),
        ('extra_scenario',lambda z:z.update(extra=z[k])),
        ('extra_class',lambda z:z[k].update(new=0)),
        ('missing_class',lambda z:z[k].pop('room')),
        ('boolean_projection',lambda z:z[k].update(room=False)),
        ('float_projection',lambda z:z[k].update(room=float(z[k]['room']))),
        ('negative_projection',lambda z:z[k].update(unknown=-1)),
        ('reassigned_class',lambda z:z[k].update(smaller=z[k]['smaller']+1,impossible=z[k]['impossible']-1)),
    ]:
        changed=deepcopy(c)
        mutate(changed['approved']['usdc'])
        rejected(label,lambda:r.verify(a,changed))
    # The data and projections can agree while the parent ticket mix rejects them.
    changed=deepcopy(a)
    changed['first']['elsewhere']['plans']={'p620000':1}
    r.verify(changed,bound.project(changed))
    rejected('changed_plans_with_matching_projections',lambda:r.verify_parent(changed,b))
    rejected('parent_control',lambda:bound.matches(changed,b))
    return dict(rows=b['scan']['rows'],totals=totals,overlapping_one_event_groups=5,
                pool_periods=18,indexes=[1,4],tamper_checks=len(caught),rejected=caught)


if __name__=='__main__':
    files={p.relative_to(LAB).as_posix():sha(p) for p in (
        HERE/'replica.py',HERE/'selection.py',HERE/'thresholds.py',SOURCE/'bound.py',SOURCE/'Plan.md',
        LAB/'screen_size'/'prices.py')}
    summary=challenge()
    print(keep('selection.json',dict(inputs=files,synthetic=summary)))
    print(summary)
