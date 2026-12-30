"""Independent comparison and reader inputs for the post-study checks."""
from cross_check import *
from math import isclose
POST='26c421b39f5aebd74888155b3886336456c59f5ebd96f424d8e75eb7af09c560'
def masks(sample,byhalf):
    # Dynamic programming counts all assignments without materializing their product.
    by=defaultdict(list)
    observed=0
    for r in sample:
        if sum(r['skips'])!=1:continue
        a,b=r['profits']['primary']
        by[tuple(r['pair'])+(r['half']if byhalf else 0,)].append((b-a,r['skips'][0]))
        if r['skips'][0]:observed+=b-a
    grouped=[]
    for seq in by.values():
        size=sum(b for v,b in seq)
        counts=[Counter() for j in range(size+1)]
        counts[0][0]=1
        for value,_ in seq:
            for idx in range(size,0,-1):
                for previous,n in counts[idx-1].items():
                    counts[idx][previous+value]+=n
        check(counts[-1].total()==comb(len(seq),size))
        grouped.append(counts[-1])
    grouped.sort(key=len)
    values=Counter({0:1})
    for group in grouped:
        nexts=Counter()
        for a,na in values.items():
            for b,nb in group.items():
                nexts[a+b]+=na*nb
        values=nexts
    total=values.total()
    check(observed in values)
    return dict(total=total,higher=sum(n for v,n in values.items()if v>observed),ties=values[observed])
def validate(source,post):
    check(post['source']==REF)
    captured={}
    for name in SYMBOLS:
        test=post['panels'][name]
        panel=source['panels'][name]
        events=panel['events']
        full=[e for e in events if e['state']=='complete'];n=len(full)
        rated=panel['models']['primary'];summary=rated['all']
        check(test['rows']==n and test['total_picks']==n*2)
        changes=Counter()
        for r in full:
            for sym,gain in zip(r['pair'],r['profits']['primary']):changes[sym]+=gain
        check(dict(changes)==test['changes_micro_by_name'])
        top=changes.most_common()[0][0]
        muted=sum(v for k,v in changes.items() if k!=top)
        check(muted==test['largest_name_muted'])
        def eq(x,y):
            check(isclose(x,y,rel_tol=1e-12,abs_tol=1e-10),'diagnostic')
        for label,field in [('primary_original_pp','base'),('primary_skip_pp','remaining'),('effect_pp','effect'),('uniform_effect_pp','expected'),('excess_pp','excess')]:
            eq(test[label],summary[field]*100/T)
        eq(test['uniform_skip_pp'],(summary['base']+summary['expected'])*100/T)
        eq(test['raw_pp'],panel['models']['raw']['all']['effect']*100/T)
        eq(test['avoided_fixed_pp'],6129*summary['skips']/(2*n)*100/T)
        eq(test['effect_pp'],sum(test[k] for k in ['raw_pp','avoided_proportional_and_floor_pp','avoided_fixed_pp']))
        for byhalf in [False,True]:
            m=masks(full,byhalf)
            raw=test['exact']['pair_half' if byhalf else 'pair']
            check(all(m[k]==raw[k] for k in m) and m['ties']+m['higher']==raw['at_least'])
            eq(raw['inclusion_share'],raw['at_least']/m['total'])
            eq(raw['residual_pp'],summary['controls']['block'if byhalf else 'pair']['residual']*100/T)
        captured[name]=dict(top=top,muted=muted/(n*2),test=test)
    return captured
def rebuild(o,x):
    for name,panel in o['raw'].items():
        result=json.loads(json.dumps(form(panel),allow_nan=False))
        check(x['panels'][name]==result,'offline mismatch')
def readall(home=D,folder=HERE):
    o,x,y,z=actual(home,folder)
    post=home/'weekly-sensitivity.json'
    check(digest(post)==POST,'revision')
    rebuild(o,x)
    return o,x,z,validate(x,json.loads(post.read_bytes()))
if __name__=='__main__':
    o,x,z,diag=readall()
    print('checks',z['checks'])
    print([(k,v['top'],v['muted'],v['test']['exact']['pair']['at_least'])for k,v in diag.items()])
