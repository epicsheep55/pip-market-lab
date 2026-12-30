"""Sparse-design audit on the authorized, closed four-start release only."""
from pathlib import Path
from collections import Counter,defaultdict
from fractions import Fraction as F
from hashlib import sha256
from itertools import combinations
import json
D=Path(__file__).resolve().parent
EXPECTED='ed4709251a6c82f3f7564b22e850b6c03eab1bb1ec2b9ef7145dbfa018a5e725'
def read():
    data=(D.parent/'architecture/handoffs/public-04.json').read_bytes()
    assert sha256(data).hexdigest()==EXPECTED
    return json.loads(data,parse_float=F)
def mean(v):
    arr=list(v)
    return sum(arr,F(0))/len(arr) if arr else None
def equal(rows,k='net'):
    g=defaultdict(list)
    for x in rows:
        if x['status']=='priced':g[x['slot']].append(x[k])
    return mean(mean(y) for y in g.values())
def rowrank(A):
    x=[[F(j) for j in row] for row in A]
    if not x:return 0
    n=0
    for i in range(len(x[0])):
        a=next((k for k in range(n,len(x)) if x[k][i]),None)
        if a is None:continue
        x[n],x[a]=x[a],x[n]
        p=x[n][i]
        x[n]=[v/p for v in x[n]]
        for r in range(n+1,len(x)):
            f=x[r][i]
            if f:x[r]=[v-f*u for u,v in zip(x[n],x[r])]
        n+=1
    return n
def support(rows):
    groups=sorted({x['slot'] for x in rows})
    assets=sorted({x['asset'] for x in rows})
    X=[[x['slot']==s for s in groups]+[x['asset']==a for a in assets]for x in rows]
    reg=[[x['yes']==y for y in (11,12)]for x in rows]
    rank0=rowrank(X)
    rank1=rowrank([r+c for r,c in zip(X,reg)])
    return dict(picks=len(rows),starts=len(groups),assets=len(assets),components=len(groups)+len(assets)-rank0,
                independent_cycles=len(rows)-rank0,score_columns_identifiable=rank1-rank0,
                residual_dimensions=len(rows)-rank1)
def compare_slots(cash):
    pair={(x['slot'],x['asset']):x for x in cash}
    assert len(pair)==len(cash)
    out=[]
    for a,b in combinations(sorted({a for _,a in pair}),2):
        slots=sorted(i for i,x in pair if x==a and (i,b) in pair)
        for i,j in combinations(slots,2):
            pts=[pair[k]for k in [(j,a),(j,b),(i,a),(i,b)]]
            weights=[1,-1,-1,1]
            signed=lambda f:sum(w*f(r) for w,r in zip(weights,pts))
            out.append(dict(assets=[a,b],slots=[i,j],score11=signed(lambda x:x['yes']==11),
                      score12=signed(lambda x:x['yes']==12),gap_pp=signed(lambda x:x['net'])))
    return out
def compute():
    pkt=read()
    rows=pkt['records']
    by=lambda role:[x for x in rows if x['comparison']==role]
    cash=by('cash')
    assert len(cash)==14 and len(rows)==94 and pkt['starts']==4
    for x in cash:
        assert F(pkt['allocation'])<x['minimum'] and x['entry_gate']==x['resale_gate']=='too_high'
        for field,m in (('gross',1000),('net',998),('stress',995)):
            exact=100*(x['later_bid']/x['ask']*F(m,1000)-1)
            assert abs(exact-x[field])<F(1,10**10)
    for summary in pkt['comparisons']:
        subset=by(summary['comparison'])
        if not subset:continue
        check=equal(subset)
        assert check is summary['net'] or abs(check-summary['net'])<F(1,10**9)
    random=by('random')
    own=[x for x in random if x['self_draw']]
    assert all(x['net']==0 and x['peers']==x['asset'] for x in own)
    rank=by('rank')
    starts=sorted(set(x['slot'] for x in cash))
    counts=Counter(x['slot'] for x in cash)
    weights=defaultdict(F)
    contrib=defaultdict(F)
    for x in cash:
        w=F(1,len(starts)*counts[x['slot']])
        weights[x['asset']]+=w
        contrib[x['asset']]+=w*x['net']
    assert sum(weights.values())==1 and sum(contrib.values())==equal(cash)
    leave_asset={a:support([x for x in cash if x['asset']!=a]) for a in weights}
    leave_slot={s:support([x for x in cash if x['slot']!=s]) for s in starts}
    leave_row=Counter(support(cash[:k]+cash[k+1:])['score_columns_identifiable'] for k in range(len(cash)))
    floors=(D.parent/'architecture/handoffs/floors-04.json').read_bytes()
    fh=sha256(floors).hexdigest()
    assert fh=='a9261708308b969e487f4f422057219e69a797498590860edbd0c517f6b3b09b'
    f=json.loads(floors)
    assert f['sources']==pkt['sources'] and len(set(f['sources']))==8
    allrow=f['all']
    v,t=f['voting'],f['tracking']
    assert f['healthy_voting']==v and not f['missed'] and f['n']==4
    assert all(s['assets']==s['pairs']==s['obs'] for s in f['by_slot'])
    for total,sub in [(allrow,f['by_slot']),(allrow,list(f['by_team'].values())),
                     (allrow,[v,t]),(allrow,list(f['by_quote'].values())),
                     (t,[f['by_team'][a] for a in ('other','stable')]),
                     (v,[b for a,b in f['by_team'].items()if a not in ('other','stable')])]:
        assert sum(s['obs'] for s in sub)==total['obs']
        for item in total['tiers']:
            m=item['minimum']
            assert m>F(pkt['allocation'])
            assert sum(x['observations'] for s in sub for x in s['tiers'] if x['minimum']==m)==item['observations']
        for s in sub:
            assert s['above']==s['obs'] and not any(s[k] for k in ('within','unknown','qualifying_pairs','within_stress'))
            assert sum(x['observations'] for x in s['tiers'])==s['obs']
    dual=sum(q['assets'] for q in f['by_quote'].values())-allrow['assets']
    assert dual==3 and sum(s['pairs'] for s in f['by_team'].values())==allrow['pairs']
    assert f['flagged']['obs']==sum(x['count']for x in rank)==15
    return dict(packet=EXPECTED,floors=fh,sources=len(pkt['sources']),
        gross_pp=equal(cash,'gross'),cash_pp=equal(cash),cash_by_slot_pp=[equal([x for x in cash if x['slot']==s])for s in starts],
        net_positive=sum(x['net']>0 for x in cash),weights=weights,contributions_pp=contrib,
        role_self=dict(rank=sum(x['count']==1 and x['asset']==x['peers']for x in rank),
          random=len(own),frozen_pp=equal(random),pooled_pp=mean(x['net']for x in random),
          conditional_pp=equal([x for x in random if not x['self_draw']])),
        support=support(cash),remove_asset=leave_asset,remove_start=leave_slot,remove_row_support=leave_row,
        four_cell_contrasts=compare_slots(cash),tier_partition=allrow,
        voting=v,tracking=t,flagged=f['flagged'],dual_base_codes=dual,
        repeated_pair_slot_rows=allrow['obs']-allrow['pairs'],
        at_least_all_four_pairs=allrow['obs']-3*allrow['pairs'],
        at_least_all_four_bases=allrow['obs']-3*allrow['assets'],
        distinction='Counts by category and slot are aggregate checks. No raw selection, fill or route verification. Additive support diagnostics are algebraic only.')
if __name__=='__main__':
    assert rowrank([[1,1],[2,2]])==1 and rowrank([[0,1],[1,0]])==2
    assert rowrank([])==0
    data=(json.dumps(compute(),default=float,indent=2)+'\n').encode()
    dest=D/'closed-04.json'
    if dest.exists():assert data==dest.read_bytes()
    else:
        with dest.open('xb')as file:file.write(data)
    print(sha256(data).hexdigest())
    o=json.loads(data)
    for key in ('support','remove_row_support','remove_start','weights','contributions_pp','role_self','four_cell_contrasts'):print(key,o[key])
