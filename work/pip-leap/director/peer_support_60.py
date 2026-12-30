"""Follow-up diagnostics on matching leaders and peer coverage. No other inputs."""
from selection_60 import read,D,H,Q,mean,show,summary,grouped,sha256,json
from itertools import combinations
from collections import Counter

def audit():
    p=read(H/'public-60.json')
    raw=read(H/'all-passed-60.json')['data']['events']
    m=read(D/'Duration-19-49-audit.json')['rows']
    groups={}
    for symbol,rows in raw.items():
        for row in rows:
            k=(row['slot']+1,row['team'],row['quote'])
            team=groups.setdefault(k,{})
            assert symbol not in team
            team[symbol]=row
    valid=0
    absent=0
    members=0
    settled=0
    choices={}
    def ret(row):
        return Q(499,5)*Q(row['bid'])/Q(row['ask'])-100
    for row in p['records']:
        if row['comparison']!='rank':continue
        k=(row['slot']+1,row['category'],row['quote'])
        known=groups[k]
        who=row['asset']
        choices[k]=who
        assert known[who]['lead'] and set(row['peers'].split())==set(known)
        assert row['count']==len(known)
        members+=len(known)
        if any(x['bid']is None for x in known.values()):
            assert row['status']!='priced'
            absent+=1
            continue
        assert row['status']=='priced'
        h=ret(known[who])-mean(ret(x)for x in known.values())
        assert abs(h-Q(row['net']))<Q(1,10**8)
        valid+=1
        settled+=len(known)
    assert len(groups)==len(choices)==145 and members==247 and settled==232
    paired=[x for x in m if x['status']=='matched']
    paired.sort(key=lambda x:(x['start'],x['team']))
    potential=[]
    used=set()
    accepted=[]
    for a,b in combinations(paired,2):
        x,y=a['symbol'],b['symbol']
        if x==y or a['team']!=b['team']:continue
        for q in ('USDT','USDC'):
            k=(a['start'],a['team'],q)
            l=(b['start'],b['team'],q)
            if choices.get(k)!=x or choices.get(l)!=y:continue
            if y not in groups[k] or x not in groups[l]:continue
            potential.append((k,l))
            if k in used or l in used:continue
            used.update([k,l])
            accepted.append(dict(team=k[1],start=k[0],later=l[0],first=x,second=y))
    # The duration handoff contains only one selected leader per category and start.
    # A later threshold-pass list is not an eligibility-independent source of swap prices.
    return dict(leader_categories=valid+absent,missing=absent,priced=valid,members=members,
        priced_members=settled,matched_leaders=len(paired),reciprocal_samples=len(potential),
        chronological_pairs_without_reuse=accepted,priced_crosses_from_leader_only=0,
        scope='Exploratory support check only. Later requalification as a passing leader cannot recover the missing counterfactual prices.')

if __name__=='__main__':
    z=audit()
    b=(json.dumps(z,indent=2)+'\n').encode()
    p=D/'Peer-support-60.json'
    if p.exists():assert p.read_bytes()==b
    else:
        with p.open('xb')as f:f.write(b)
    print(sha256(b).hexdigest(),z)
