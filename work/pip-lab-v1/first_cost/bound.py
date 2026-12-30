"""A parity bound in nanodollars. It does not construct an order."""
from collections import Counter
from itertools import product

KINDS=('usdc','wrapped','other','elsewhere')
GROUPS=('first','approved','risk','quoted','all_approvals')
CASES=tuple(product((60,45,75),(165,170),(0,1,2),(0,90,160)))
LABELS=('unknown','impossible','smaller','room')
RECORDED=('conflict','missing','unbound','bound','invalid','unavailable','unsupported','history','tie')
def require(q):
    if not q:raise ValueError('invalid bound or sample')
def valid(x):
    return type(x)is int and 420000<=x<=820000
def name(c):
    return 's%d_w%d_n%d_t%d'%c
def limit(c):
    require(type(c)is tuple and all(type(k)is int for k in c)and c in CASES)
    sol,width,count,extra=c
    size=(128+width if count else 0)+(293 if count==2 else 0)+(128+extra if extra else 0)
    cost=(50000+2575*size)*sol
    exit_fee=50000*sol
    hi=(820000000-cost)//1000
    return cost,exit_fee,hi
def test(p,c):
    if not valid(p):return 'unknown'
    cost,fee,maximum=limit(c)
    use=min(p,maximum)
    amount=1000*use
    if (use<420000 or 97*amount-100*fee<=85*(amount+cost)
        or 100*(amount-2*fee)<95*amount):
        return 'impossible'
    return 'smaller' if use<p else 'room'
def classify(row):
    if row['pool'][3]!='pumpswap':return 'elsewhere'
    return {'direct':'usdc','wrapped':'wrapped','other':'other'}[row['denomination']]
def empty():
    return {g:{k:dict(n=0,recorded=Counter(),plans=Counter())for k in KINDS}for g in GROUPS}
def plain(out):
    for z in out.values():
        for x in z.values():
            for k in ('plans','recorded'):x[k]=dict(x[k])
    return out
def sample(visits,vetoes):
    out=empty()
    def add(g,v,duplicate):
        b=out[g][classify(v)]
        b['n']+=1
        p=v['proposed']
        b['plans']['p'+str(p)if valid(p)else 'unknown']+=1
        b['recorded']['tie'if duplicate else 'history' if not v['clean']else v['quote_kind']]+=1
    for pool,seq in visits.items():
        seen=set()
        counts=Counter(v['at'] for v in seq)
        prev=None
        for v in seq:
            require(pool==v['pool']and (prev is None or prev<=v['at']))
            prev=v['at']
            tie=counts[prev]>1
            if v['approved']:add('all_approvals',v,tie)
            for group,ok in [('first',True),('approved',v['approved']),
                    ('risk',len(v['yes'])>=7 and vetoes<=v['yes']),
                    ('quoted',v['lot']is not None and v['quote_kind']in ('bound','unbound'))]:
                if ok and group not in seen:
                    add(group,v,tie);seen.add(group)
    return plain(out)
def merge(rows):
    out=empty()
    for row in rows:
        for g,b in row.items():
            for key,z in b.items():
                q=out[g][key]
                q['n']+=z['n']
                for name in ('recorded','plans'):q[name].update(z[name])
    return plain(out)
def plan_tally(items):
    tiers=Counter();cents=Counter()
    for a in items:
        for k,n in a['plans'].items():
            if k=='unknown':
                tiers['unusable']+=n;cents['unusable']+=n
                continue
            p=int(k[1:])
            tiers[{420000:'low',620000:'middle',820000:'high'}.get(p,'other')]+=n
            cents['other'if p%10000 else 'c'+str(p//10000)]+=n
    return dict(tiers),dict(cents)
def matches(data,parent):
    require(set(data)==set(GROUPS))
    for g,z in data.items():
        require(set(z)==set(KINDS))
        combined=Counter()
        for key,x in z.items():
            require(set(x)=={'n','recorded','plans'})
            require(type(x['n'])is int and x['n']>=0)
            require(set(x['recorded'])<=set(RECORDED))
            for p in x['plans']:
                require(p=='unknown'or len(p)==7 and p[0]=='p'and p[1:].isascii()and p[1:].isdigit()and valid(int(p[1:])))
            for a in ('plans','recorded'):
                require(all(type(k)is int and k>0 for k in x[a].values()))
                require(sum(x[a].values())==x['n'])
            combined.update(x['recorded'])
        if g=='all_approvals':
            require(sum(combined.values())==parent['scan']['approvals'])
        else:
            d=parent['groups'][g]
            require(sum(combined.values())==d['anchors']and dict(combined)==d['recorded'])
            require(plan_tally(z.values())==(d['ticket'],d['cents']))
    for k in KINDS:
        n={g:data[g][k]['n']for g in GROUPS}
        require(all(sum(r['plans'].values())<=parent['scan']['rows']for r in (data[g][k]for g in GROUPS)))
        require(n['approved']<=n['risk']<=n['first']and n['quoted']<=n['first'])
        require(n['approved']<=n['all_approvals']and bool(n['approved'])==bool(n['all_approvals']))
        for a in ('plans','recorded'):
            require(Counter(data['approved'][k][a])<=Counter(data['all_approvals'][k][a]))
    for k,key in [('usdc','direct'),('wrapped','wrapped')]:
        a=data['quoted'][k];b=parent['quoted_by_asset'][key]
        require(a['n']==b['anchors']and a['recorded']==b['recorded'])
        require(plan_tally([a])==(b['ticket'],b['cents']))
    require(data['quoted']['other']['n']==data['quoted']['elsewhere']['n']==0)
def project(rows):
    def scenario(z,case):
        count=dict.fromkeys(LABELS,0)
        for key,n in z['plans'].items():
            p=None if key=='unknown'else int(key[1:])
            count[test(p,case)]+=n
        require(sum(count.values())==z['n'])
        return count
    return {g:{k:{name(c):scenario(z[k],c)for c in CASES}for k in KINDS[:2]}for g,z in rows.items()}
