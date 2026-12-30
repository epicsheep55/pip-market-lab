"""Offline selection from a fixed public Raydium inventory."""
from discover import *
INDEX='c3ecfc18e20ff27d7434992a2e73f571f18b2b31549d647a82beff97301128e1'
SPL='TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA'
CLOCK='SysvarC1ock11111111111111111111111111111111'
NAMES={v:k for k,v in KEYS.items()}
def strict(j):
    def conv(pairs):
        v=dict(pairs);check(len(v)==len(pairs),'duplicate property')
        return v
    return json.loads(j,object_pairs_hook=conv,parse_constant=lambda x:check(False))
def pair(raw,x,y):
    data=strict(raw);check(data['success']is True)
    rows=data['data']['data'];check(isinstance(rows,list)and len(rows)<=30)
    for r in rows:
        check(address(r['id'])and address(r['programId']),'pool')
        m=[r[k]for k in ['mintA','mintB']]
        check(all(f['chainId']==101 for f in m),'chain')
        check({f['address']for f in m}=={KEYS[x],KEYS[y]},'asset disagreement')
        tvl=r['tvl']
        check(type(tvl) in (float,int) and math.isfinite(tvl) and 0<=tvl<10**14,'liquidity')
    return rows
def screen(items):
    counts=Counter(x['id']for _,x in items)
    groups=defaultdict(list);reasons=Counter()
    for p,x in items:
        if counts[x['id']]!=1:reasons['duplicate']+=1;continue
        if x['programId']not in INVERSE:reasons['program']+=1;continue
        if x['tvl']<=0:reasons['empty']+=1;continue
        groups[p,INVERSE[x['programId']]].append(x)
    selected=[]
    for (p,k),rows in sorted(groups.items()):
        r=min(rows,key=lambda x:(-x['tvl'],x['id']))
        reasons['lower']+=len(rows)-1
        selected.append(dict(label=p,kind=k,public_id=r['id'],tvl=r['tvl'],pool_size=len(rows)))
    return dict(selected=selected,reasons=dict(reasons),count=len(items))
def inventory():
    guard()
    manifest=prior(BLOB/'index.json');check(sha(manifest)==INDEX)
    meta=strict(manifest)
    check(meta['design']==DOC and meta['code']==sha(prior(HERE/'discover.py')))
    rows=[];missing={}
    for (x,y),d in zip(PAIRS,meta['records'],strict=True):
        p=x+'-'+y;check(d['pair']==p)
        raw=prior(BLOB/(p+'.json'));check(sha(raw)==d['hash'])
        if d['status']!='ok':
            missing[p]='provider';continue
        try:records=pair(raw,x,y)
        except (TypeError,KeyError,ValueError,ArithmeticError):
            missing[p]='malformed';continue
        if not records:missing[p]='empty'
        rows.extend((p,r)for r in records)
    return screen(rows)|dict(missing=missing)
if __name__=='__main__':
    info=inventory()
    print(info['count'],len(info['selected']),info['reasons'],info['missing'])
    for row in info['selected']:print(row['label'],row['kind'],row['tvl'])
