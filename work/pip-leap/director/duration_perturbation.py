"""Synthetic stress cases from the R83 independent review. No recorded observations."""
from duration_audit import audit, SYNTHETIC
from fractions import Fraction as F
from pathlib import Path
from copy import deepcopy
import json
from hashlib import sha256

def score(blob):
    wire=json.dumps(blob).encode('utf-8')
    return audit(wire,sha256(wire).hexdigest(),'synthetic')

def grid(blob):
    return {(x['start'],x['team']):x for x in blob['rows']}

def test():
    raw=(Path(__file__).resolve().parent.parent/'architecture'/'duration'/'Example.json').read_bytes()
    base=audit(raw,SYNTHETIC,'synthetic')
    blob=json.loads(raw)
    seat=grid(blob)
    selected=[k for k,r in seat.items() if r['state']=='selected']
    eligible={19,31,49}
    def weights(k):
        if k[0]==19:return F(1,6)
        if k[0]in (31,49):return F(1,3)
        return F(0)

    assert len(selected)==7 and sum(map(weights,selected))==1
    summary=base['matched'][20]
    changes=0
    for key in selected:
        role=seat[key]['observations']
        for j,v in enumerate(role):
            if v['bid']is None:continue
            temp=deepcopy(blob)
            grid(temp)[key]['observations'][j]['bid']=str(int(v['bid'])+1)
            result=score(temp)
            for bps,p in result['matched'].items():
                w=weights(key)*F(10000-bps,10000)
                original=base['matched'][bps]
                expected=tuple(old+(w if j==index else 0)
                               for index,old in enumerate(original['net_versus_cash']))
                assert p['net_versus_cash']==expected and set(p['by_start'])==eligible
                assert p['long_minus_short']==expected[2]-expected[0]
                changes+=1
    assert changes==60

    # Two independent exclusions yield identical endpoint summaries although
    # exposure, evidence, and the number of contributing teams differ.
    x=[F(98),F(104),F(102)]
    y=[F(105),F(105),F(99)]
    def aggregate(x_count,y_count):
        return tuple((a*x_count+b*y_count)*F(499,500)/(x_count+y_count)-100 for a,b in zip(x,y))
    assert aggregate(5,1)==summary['net_versus_cash']
    assert aggregate(3,1)!=summary['net_versus_cash']
    assert aggregate(3,1)[2]-aggregate(3,1)[0]==summary['without_best']

    # Changing membership can preserve *every* aggregate mean and count.
    copy=deepcopy(blob)
    m=grid(copy)
    invalid=next(k for k,v in m.items()if v['state']=='invalid')
    other=(31,invalid[1])
    assert m[other]['state']=='empty'
    for field in ['state','exclusions']:
        m[invalid][field],m[other][field]=m[other][field],m[invalid][field]
    moved=score(copy)
    assert moved['starts']==base['starts'] and moved['team_cells']==base['team_cells']
    for bps,out in moved['matched'].items():
        original=base['matched'][bps]
        for key in ['net_versus_cash','long_minus_short','leaders','signs','transitions','without_best','disjoint_delta']:
            assert out[key]==original[key]
        assert sorted(out['by_start'])==[19,43,49] and out['omitted_start']==43
    assert moved['start_state']!=base['start_state']
    copy=deepcopy(blob)
    a,b=[r['observations'][0]for r in copy['rows']if r['start']==19 and r['state']=='selected']
    a['bid'],b['bid']=b['bid'],a['bid']
    swapped=score(copy)['matched'][20]
    assert swapped['net_versus_cash']==summary['net_versus_cash']
    assert swapped['by_start']==summary['by_start']
    assert swapped['signs']==summary['signs']
    assert swapped['transitions']!=summary['transitions']
    return dict(weight_checks=changes,matching_aggregate_collisions=3)

if __name__=='__main__':print(test())
