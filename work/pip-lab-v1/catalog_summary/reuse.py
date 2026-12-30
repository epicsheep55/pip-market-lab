"""Measure unique dated work once across three rule displays. Never reads raw quotes."""
from pathlib import Path
from decimal import Decimal as D
import json,hashlib,sys
from collections import Counter
assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__ and sys.version_info[:2]==(3,12)
HERE=Path(__file__).resolve().parent
def h(b):return hashlib.sha256(b).hexdigest()
def analyze(x):
    assert x['independent_agreement'] is True and 'coinlore.com' in x['attribution']
    assert len(x['pairs'])==len(x['slots'])-1==11
    metrics=Counter()
    dist=Counter()
    dollars=('gross','net20','net50')
    by=Counter()
    exposure=Counter()
    details=[]
    for t,u in zip(x['slots'],x['slots'][1:]):
        pair=x['pairs'][t+'-'+u]
        assert set(pair)=={'liquid','core','broad'}
        hits={}
        names={}
        for rule,account in pair.items():
            legs=account['legs']
            assert len(legs)==account['slots']<=5
            assert len({row['id']for row in legs})==len(legs)
            good=sum(row['status']=='matched' for row in legs)
            assert good==account['priced']
            metrics['references']+=len(legs)
            metrics['priced']+=good
            for r in legs:
                assert hits.setdefault(r['id'],r)==r
            names[rule]={r['id']for r in legs}
        metrics['distinct']+=len(hits)
        metrics['unique_priced']+=sum(r['status']=='matched'for r in hits.values())
        for identifier,row in hits.items():
            dist[sum(identifier in m for m in names.values())]+=1
        if any(pair[k]['state']not in ('idle','observed')for k in ('broad','core')):
            metrics['unpriced_periods']+=1
            continue
        a,b=names['broad'],names['core']
        metrics['fully_observed']+=1
        metrics['same_sets']+=int(a==b)
        metrics['same_picks']+=len(a&b)
        metrics['broad_only']+=len(a-b)
        metrics['core_only']+=len(b-a)
        record=dict(t=t,shared=len(a&b),added=len(a-b),removed=len(b-a))
        for f in dollars:
            different=sum((D(hits[i][f])for i in a-b),D(0))-sum((D(hits[i][f])for i in b-a),D(0))
            shown=D(pair['broad'][f])-D(pair['core'][f])
            assert abs(different-shown)*2_000_000<=len(a^b)+2
            record[f]=str(different)
            by[f]+=different
            if f=='net20':exposure['positive']+=int(different>0)
        details.append(record)
    assert sum(dist.values())==metrics['distinct'] and sum(k*v for k,v in dist.items())==metrics['references']
    assert metrics['references']==sum(q['slots']for q in x['summary'].values())
    assert metrics['priced']==sum(q['matched']for q in x['summary'].values())
    primary=x['paired']['broad_minus_core']
    assert metrics['fully_observed']==primary['pairs'] and metrics['unpriced_periods']==primary['excluded']
    for f in dollars:
        if primary['pairs']:
            assert abs(by[f]-D(primary['difference'][f]))*2_000_000<=metrics['broad_only']+metrics['core_only']+1
        else:assert primary['difference'][f] is None
    assert exposure['positive']==primary['more_after_20']
    return dict(source=x['attribution'],counts=dict(metrics),multiplicity=dict(dist),periods=details,verified_summary=primary)
if __name__=='__main__':
    cmd,key=sys.argv[1:]
    assert cmd in ('save','verify')
    path=HERE.parent/'teams/broad_catalog/Final.json'
    assert path==path.resolve() and path.is_file() and h(path.read_bytes())==key
    summary=analyze(json.loads(path.read_bytes()))
    summary.update(key=key,study=h((HERE/'Reuse.md').read_bytes()),script=h(Path(__file__).read_bytes()))
    out=(json.dumps(summary,sort_keys=True,indent=2)+'\n').encode('ascii')
    dest=HERE/'Shared.json'
    if cmd=='save':
        with dest.open('xb') as f:f.write(out)
    assert dest.read_bytes()==out
    print(summary['source'],h(out),summary['counts'],summary['multiplicity'],summary['verified_summary'])
