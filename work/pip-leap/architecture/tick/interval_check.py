"""Supplement. Interval arithmetic around the reported volume quantities."""
from summary_tick import *
from decimal import ROUND_CEILING,ROUND_FLOOR
def endpoints(text):
    d=D(text)
    u=D(1).scaleb(d.as_tuple().exponent)
    return d-u,d+u,u
def bounds(row,delta):
    a,b,_=endpoints(row['lastQty'])
    v,w,_=endpoints(row['volume'])
    q,r,uq=endpoints(row['quoteVolume'])
    _,_,ux=endpoints(row['weightedAvgPrice'])
    lo,hi=map(D,[row['lowPrice'],row['highPrice']])
    strict(a>0 and v>b and q>0,'quantity_interval')
    qlo=q+min(delta*a,delta*b)-uq
    qhi=r+max(delta*a,delta*b)+uq
    strict(qlo>0,'turnover_interval')
    m=(qlo/w).quantize(ux,rounding=ROUND_FLOOR)-ux
    n=(qhi/v).quantize(ux,rounding=ROUND_CEILING)+ux
    strict(lo<=m<=n<=hi,'average_interval')
    return (qlo,qhi),(m,n)
def scorebounds(masks):
    check(masks and all(len(k)==12 and set(k)<={'1','0'}for k in masks))
    def passes(z):return z[:2]=='11'and z.count('1')>=10
    low=''.join(min(col)for col in zip(*masks))
    high=''.join(max(col)for col in zip(*masks))
    uncertain=[k for k,a,b in zip(panel.AGENTS,low,high)if a!=b]
    return passes(low),passes(high),uncertain
def labels(s,r,meta,btc,team,hist,when,primary):
    base=bits(panel.evaluate(s,team,btc,hist,when))
    check(primary['mask']==base.mask)
    c=primary['case'];tick=D(c['step'])
    with localcontext()as ctx:
        ctx.prec=300
        md,models=supported(s,r,meta)
        check(c['modes']==md['modes'])
        grids=[bounds(r,sign*tick)for sign in (-1,1)]
    full=c['linked']['paths'];suspect=set()
    lower=upper=False
    for j,((turn,vwap),paths)in enumerate(zip(grids,models)):
        cases={x['priceChangePercent']:x for x in paths['daily'].values()}
        masks=set()
        for rep,volume,avgprice in itertools.product(cases.values(),turn,vwap):
            try:
                price=baseline(dict(rep,weightedAvgPrice=raw(avgprice),quoteVolume=raw(volume)),meta,when)
                v=bits(panel.evaluate(price,team,price if s.base=='BTC'else btc,hist,when))
            except (KeyError,ValueError,ArithmeticError,TypeError)as e:raise Unsupported('precision_parser')from e
            masks.add(v.mask)
        # Every primary ballot is contained coordinate-wise, including non-corner patterns.
        for m in full:
            check(all(m[j][i]in col for i,col in enumerate(zip(*masks))),'outside corner bound')
        must,may,uncertain=scorebounds(masks)
        suspect.update(uncertain)
        if base.passed:
            lower|=not may;upper|=not must
        else:
            lower|=must;upper|=may
    outcome='sensitive'if lower else'uncertain'if upper else'stable'
    if outcome!='uncertain':check(classid(primary)==outcome,'tightened with uncertainty')
    return outcome,sorted(suspect)
def supplement(z):
    check(z['code']==ANHASH)
    inputs={};history=defaultdict(list)
    for fn,h in z['source']:
        if h is None:continue
        m=re.fullmatch(r'(local|info|tick)-(\d{3})\.json\.gz',fn)
        check(m)
        k=m[1];i=int(m[2])
        fp=name(k,i);check(fp.name==fn and digest(fp.read_bytes())==h)
        from observe_tick import expand
        x=expand(fp)
        if x['status']!='ready':continue
        if k=='local':
            for sym,key,at,p,bid,ask in x['data']['rows']:
                history[sym,key].append((x['received'],at,p,bid,ask))
        else:inputs[k,i]=x
    original=defaultdict(list)
    for row in z['rows']:
        if row['eligible']:original[row['slot']].append(row)
    totals={k:Counter()for k in ('flags','nines','other')}
    issues=Counter();affected=[]
    for i,rows in sorted(original.items()):
        values,selected,stats=table(inputs['info',i//3],inputs['tick',i])
        for record0 in rows:
            k=record0['symbol'];team=record0['team'];t=record0['decision']
            s,r,meta=values[k]
            btc=values['BTC'+s.quote][0]
            prior,same=anchors(history[k,team],s,t)
            check(not same and k in selected)
            original_status=classid(record0)
            detail='';uncertain=[]
            try:
                out,uncertain=labels(s,r,meta,btc,team,prior,t,record0)
            except Unsupported as exc:
                detail=str(exc);issues[detail]+=1
                out='uncertain'
            counts=totals[score(record0)]
            counts[out]+=1
            if out=='uncertain'and original_status!='ambiguous':counts['additional']+=1
            if uncertain:counts['some_votes_uncertain']+=1
            if out=='uncertain' or uncertain:
                affected.append(dict(slot=i,symbol=k,model=original_status,envelope=out,issue=detail,checks=uncertain))
    check(sum(t[k] for t in totals.values()for k in ('sensitive','stable','uncertain'))==sum(map(len,original.values())))
    return dict(study=z['code'],code=digest(Path(__file__).read_bytes()),method=digest((DIR/'Rounding.md').read_bytes()),
                n=z['n'],supported=totals,issues=issues,details=affected)
def save(n):
    z,h=read_result(n)
    r=supplement(z)|dict(input=h)
    retain(RESULTS/f'Intervals-{n:02d}.json',J(r))
    print(r['supported'],r['issues'])
if __name__=='__main__':save(int(sys.argv[1]))
