"""Assemble all observed cells. Do not drop incomplete or cash-only comparisons."""
from choice import *
from referee import compare
from statistics import mean
from collections import Counter
from itertools import product
DESIGNATED=('fresh',820000,'screen')
def scrub(v):
    if isinstance(v,dict):return {str(k):scrub(x)for k,x in v.items()}
    if isinstance(v,list):return [scrub(x)for x in v]
    if isinstance(v,F):return str(v)
    return v
def weigh(rows,method):
    main=audit(rows,method)
    matched=[r for r in rows if r['status']=='compared']
    cells=[r[method]for r in matched]
    complete=[x for x in cells if x['difference']is not None]
    diffs=[F(x['net']['cash'])-F(x['net']['tokens'])for x in complete]
    require(main['entry']==len(cells)and main['paired']==len(complete),'coverage')
    require(sum(diffs,F())==F(main['mean'] or 0)*len(diffs),'paired mean')
    if len(diffs)>1:
        require(sum(diffs,F())-max(diffs)==F(main['without_high'])*(len(diffs)-1),'largest')
    for key in ('cash','tokens'):
        selected=Counter(r['choice'][key]for r in cells)
        before=[]
        after=[]
        same=[]
        for record in matched:
            p=record[method];s=p['choice'][key]
            if s=='hold':continue
            result=record['sales'][s]
            if result['status']!='priced':continue
            before.append(F(result['before_storage']))
            after.append(F(result['net']))
            same.append(p['difference']is not None)
        core=main['by_rule'][key]
        core['selected']={name:selected[name]for name in ('direct','bridge','hold')}
        core['before_up']=sum(v>0 for v in before)
        core['before_mean']=str(mean(before))if before else None
        core['net_priced_mean']=str(mean(after))if after else None
        require(core['completed']==len(before)and core['attempt']==len(cells)-selected['hold'],'sales')
        require(core['gains']==sum(v>0 for v in after)and core['losses']==sum(v<0 for v in after))
        require(sum(v for v,paired in zip(after,same,strict=True)if paired)==F(core['mean']or 0)*len(diffs),'per rule')
    return main
def build(pairs,pin):
    groups=[];plates=[];prices=Counter()
    missing=[]
    for n,a,b,o,c in pairs:
        if o is None:
            missing.append(n)
            require(c is None,'missing start')
        else:compare(a,o,prices,b,c)
        groups.append(dict(id=n,slot=a['slot'],when=a['clock'],end=b['clock'],
                    entry=None if o is None else o['mark'],exit=None if c is None else c['mark']))
        for idx,(plan,asset,setup)in enumerate(product(TICKETS,ASSETS,SETUPS)):
            row=dict(pair=n,asset=asset,plan=plan,accounts=setup)
            if o is None:
                plates.append(dict(row,principal=None,issue='missed opening',paths={},selected=None,status='missing entry'))
                continue
            z=o['rows'][idx];scored=c['results'][idx]
            require(all(z[k]==scored[k]==row[k]for k in ('asset','plan','accounts')))
            plates.append(row|z|scored)
    totals=[]
    for p,s in product(TICKETS,SETUPS):
        candidates=[row for row in plates if row['plan']==p and row['accounts']==s]
        require(len(candidates)==len(groups)*3,'denominator')
        methods={k:weigh(candidates,k)for k in ('screen','price_only')}
        reasons={}
        for style in PATHS:
            available=sum(r['paths'].get(style,{}).get('ok')is True for r in candidates)
            why=Counter()
            for c in candidates:
                path=c['paths'].get(style)
                if not path:why[c['issue']]+=1
                elif not path['ok']:why[path['stage']]+=1
                elif not path['passed']:
                    why.update(k for k,v in path['tests'].items()if not v)
            reasons[style]=dict(available=available,issues=dict(why))
        totals.append(dict(plan=p,accounts=s,methods=methods,screening=reasons))
    return dict(pin=pin,first=groups[0]['id'],last=groups[-1]['id'],series=groups,missing=missing,
          storage=proof(),comparisons=plates,totals=totals,checked=dict(prices))
def material(end,pin):
    require(end in SERIES,'reading')
    verify_code(pin)
    for n in SERIES:
        if n>end:break
        shown=inspect(n,pin)
        a,_=view(str(n)+'a')
        b,_=view(str(n)+'b')
        closed=output(n,pin)
        yield n,a,b,shown['selection'],closed['data']
def report(end,pin):
    return build(material(end,pin),pin)
def synthetic():
    from test_oracle import synthetic as pair
    records=[]
    for n in SERIES:
        a,b=pair(n+6)
        a['slot']=str(n)+'a';b['slot']=str(n)+'b'
        o=decisions(a,proof()) if n!=8 else None
        c=outcome(o,b)if o else None
        records.append((n,a,b,o,c))
    return build(records,'fixture')
if __name__=='__main__':
    z=synthetic()if sys.argv[1:]==['fixture']else report(int(sys.argv[1]),sys.argv[2])
    m=z['totals'][0]['methods']['screen']
    print(z['last'],z['checked'],len(z['comparisons']),m['entry'],m['paired'],m['different'],hashb(value(z)))
