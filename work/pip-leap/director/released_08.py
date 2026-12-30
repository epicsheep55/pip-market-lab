"""Audit released snapshots only. All differences are percentage points."""
from collections import Counter,defaultdict
from statistics import median
from pathlib import Path
from hashlib import sha256
from fractions import Fraction as Q
import json
D=Path(__file__).resolve().parent
d=D.parent/'architecture'/'handoffs'
def read(name,h):
    buf=(d/name).read_bytes()
    assert sha256(buf).hexdigest()==h
    return json.loads(buf,parse_float=Q)
six=read('public-06.json','3fdaa9be14ed40bfd2c8ec7279e55015608ff2249c9b839878c0784ba7657bce')
f=read('floors-06.json','6c380f3cff4c710d5ee70f3dc5e7e7fb46878df261eb0e90ba04ec01b59551c2')
five=read('public-05.json','6dec3bf4969940b80a23119260801964bd582dc2609bbc9e3dd4e0f052f738ed')
check=read('floors-05.json','1c0473e10111abd1931e49b4b3e01e80793a470b548932163b6afc6251b82a03')
assert six['records'][:len(five['records'])]==five['records']
assert six['sources']==f['sources'] and six['sources'][:10]==five['sources']==check['sources']
assert f['by_slot'][:5]==check['by_slot']

eight=read('public-08.json','ecd2f2ba24d9c99b146ce60655eb807a1652606be3632bedcd7f0dfbbef836d0')
g=read('floors-08.json','052f4cda974c0d327f73e838b24c4cb47c40a42c82acf7c30414627d1eb43cc7')
assert eight['records'][:len(six['records'])]==six['records']
assert eight['sources']==g['sources'] and eight['sources'][:12]==six['sources']
assert g['by_slot'][:6]==f['by_slot']

def mean(values):
    z=list(values)
    return sum(z,Q(0))/len(z) if z else None

def exact(x,y,places=9):
    assert (x is None and y is None) or abs(x-y)<Q(1,10**places),(x,y)

def cash(row):
    return 100*(row['later_bid']/row['ask']*Q(499,500)-1)

def group(rows,func):
    groups=defaultdict(list)
    for r in rows:groups[r['slot']].append(func(r))
    return {k:mean(v) for k,v in sorted(groups.items())}

def validate(r):
    by_type=defaultdict(list)
    summaries={s['comparison']:s for s in r['comparisons']}
    assert len(summaries)==len(r['comparisons'])
    for a in r['records']:by_type[a['comparison']].append(a)
    for k,s in summaries.items():
        rows=by_type[k]
        assert len(rows)==s['selected'],k
        chosen=[a for a in rows if a['status']=='priced']
        assert len(chosen)==s['paired']
        outcomes=group(chosen,lambda a:a['net'])
        assert len(outcomes)==s['starts'] and set(map(str,outcomes))==set(s['outcomes'])
        for j,v in outcomes.items():exact(v,s['outcomes'][str(j)])
        exact(mean(outcomes.values()),s['net'])
        if outcomes:exact(median(outcomes.values()),s['net_median'])
    for k in ('cash','score10','score11','score12'):
        for a in by_type[k]:
            assert a['entry_gate']=='too_high' and a['resale_gate']=='too_high'
            assert a['minimum']==5
            if a['status']=='priced':exact(cash(a),a['net'])
    return summaries,by_type

def audit(r,floors):
    s,by_type=validate(r)
    leaders=by_type['cash']
    def key(a):return (a['slot'],a['category'],a['quote'],a['asset'])
    def index(name):
        pack=by_type[name]
        assert len(pack)==len(set(key(x)for x in pack))
        return {key(x):x for x in pack}
    arms={q:index(q)for q in ('cash','rank','random','clearedMean')}
    assert all(set(dct)==set(arms['cash'])for dct in arms.values())
    widths=Counter()
    multi=index('multiRank')
    by_slot=Counter(a['slot']for a in leaders)
    multi_exact=[]
    for z,row in arms['rank'].items():
        peers=row['peers'].split()
        assert len(peers)==row['count'] and row['asset'] in peers
        widths[len(peers)]+=1
        if len(peers)==1:
            exact(row['net'],0)
        else:
            exact(row['net'],multi[z]['net'])
            multi_exact.append(dict(slot=z[0],category=z[1],eligible=peers,
              differential=row['net'],denominator=by_slot[z[0]]*len(by_slot)))
        for v in arms.values():
            assert all(v[z][f]==row[f]for f in ('ask','bid','later_bid','yes','minimum'))
    assert widths[1]+len(multi)==len(leaders)
    initial=group(leaders,cash)
    mu=mean(initial.values())
    exact(mu,s['cash']['net'])
    names=set(a['asset']for a in leaders)
    removal={}
    for keyname in sorted(names):
        x=group([a for a in leaders if a['asset']!=keyname],cash)
        removal[keyname]=mean(x.values())
        exact(removal[keyname],s['cash']['remove_asset'][keyname])
    implied={k:mu-s[k]['net']for k in ('random','rank','clearedMean')}
    slot_weight=defaultdict(Q)
    for a in leaders:slot_weight[a['asset']]+=Q(1,len(initial)*by_slot[a['slot']])
    assert sum(slot_weight.values())==1
    score_keys={k:set(index(k))for k in ('score10','score11','score12')}
    union=set.union(*score_keys.values())
    all_rank={(a['slot'],a['category'],a['quote'],asset)for a in by_type['rank']for asset in a['peers'].split()}
    assert len(all_rank)==floors['flagged']['obs']
    assert union<=all_rank
    for item in ('voting','tracking','all','flagged'):
        v=floors[item]
        assert sum(g['observations']for g in v['tiers'])==v['obs']==v['above']
        assert not any(v[g]for g in ('within','within_stress','unknown','qualifying_pairs'))
    assert floors['tracking']['obs']+floors['voting']['obs']==floors['all']['obs']
    flat_fee_bp=(
                       10000*(1-Q(499,500)/(1+mu/100)))
    return dict(slots=r['starts'],leaders=len(leaders),returns=initial,cash_net=mu,
        row_net=mean(cash(a)for a in leaders),positive_slots=sum(v>0 for v in initial.values()),
        positive_leaders=sum(cash(a)>0 for a in leaders),conditional_comparator_net=implied,
        implied_flat_haircut_basis_points=flat_fee_bp,
        asset_removals=removal,start_weight_by_label=slot_weight,
        rank_sizes=widths,multi=multi_exact,rank_coverage_weight=sum(Q(1,x['denominator'])for x in multi_exact),
        extra_flag_vs_cash=sorted(all_rank-set(arms['cash'])),extra_flag_vs_scores=sorted(all_rank-union),
        extra_score_vs_cash=sorted(union-set(arms['cash'])),n_summaries=len(s),n_records=len(r['records']))

if __name__=='__main__':
    report=audit(eight,g)
    dest=D/'released-08.json'
    data=(json.dumps(report,indent=2,default=str)+'\n').encode()
    if dest.exists():assert dest.read_bytes()==data
    else:
        with dest.open('xb')as out:out.write(data)
    print(sha256(data).hexdigest())
    print({k:float(v)if isinstance(v,Q)else v for k,v in report.items() if k not in ('asset_removals','returns')})
