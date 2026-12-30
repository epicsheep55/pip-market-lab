"""Reconcile missing-hour causes and the independent exit accounting checks."""
import hashlib,json,sys
from pathlib import Path
RUN=Path(__file__).resolve().parent
T=RUN.parents[1]/'teams'
def obj(p,h):
    assert p==p.resolve()and p.is_relative_to(T) and p.is_file()
    b=p.read_bytes()
    assert hashlib.sha256(b).hexdigest()==h
    return json.loads(b)if p.suffix=='.json'else b
def main():
    assert sys.version_info[:2]==(3,12) and __debug__
    p=T/'gap_review'
    g=obj(p/'Checks.json','8e24da85cc4021edc278c64c9ce89101321e0756cad5893867ec4e175fcc8087')
    obj(p/'results/Receipt.json',g['primary'])
    obj(p/'review/v2/Independent.json',g['independent'])
    combined=g['match']['combined']
    assert combined['cases']==2952 and combined['blocked']==combined['class_shared']+combined['class_common']==860
    assert combined['blocked_spans']==47 and combined['blocked_hours']==17 and g['match']['affected_utc_hours']==176
    assert g['post_gap']['cases']==72 and g['post_gap']['timing']=={'before_next_bucket':32,'later':40}
    d=T/'exit_costs'
    c=obj(d/'checks.json','2d0a940bf506c1fb5f5ce7d719d7db26b57cff36aa80750c62c519b29899b07f')
    r=obj(d/'challenge/receipt.json','e736b8008989d17094d84ca56d65aadc33a7b9535f2b44a7813b83154ff952a2')
    assert c['checked']==len(c['probes'])==28 and all(c['probes'].values())
    inputs={k:obj(d/k,h)for k,h in c['hashes'].items()}
    grid=inputs['grid.json']
    m=inputs['summary.json']
    assert len(grid)==m['cases']==48 and m['paths']==len(inputs['paths.json'])==528
    assert m['paired']==m['higher']+m['lower']+m['equal']==174
    z=r['pairs']
    assert sum(z.values())==528 and z['staged_higher']==m['higher']and z['single_higher']==m['lower']
    assert sum(bool(g['failures'])for g in grid)*11==z['blocked']==242
    assert r['checks']['inverse']==576 and r['checks']['refusal']==48
    sel={x['id']:x for x in grid}
    for k,target in [('standard-165-820000-asset',1094480),('stress-165-820000-asset',1117354),('standard-165-820000-asset_then_bridge',1159931)]:
        assert sel[k]['break_even']['held']['price']==target and not sel[k]['failures']
    print('verified',len(inputs),g['post_gap']['cases'],combined['blocked'],len(grid),z)
if __name__=='__main__':main()
