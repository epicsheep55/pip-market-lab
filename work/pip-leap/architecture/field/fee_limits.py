"""A separate diagnostic of the network charge at an identical sale quantity."""
from fractions import Fraction as Q

P=620000
PER=6129
SCALE=100000
NORMAL=50000
LOW=5000
ONE=754475
TICKERS=('RAY','JUP','PYTH','JUP','RAY','PYTH','PYTH','RAY','JUP','PYTH','JUP','RAY')
KEYS=('flat','tiny','switch','gain')

def require(x):
    if not x:raise ValueError('Fee comparison inconsistent')

def outcome(sale,leg=0,deposit=0):
    require(type(sale)is int and 1<=sale<10**17)
    require(type(leg)is int and leg>=0 and type(deposit)is int and deposit>=0)
    return (sale-P)*SCALE-PER*(2*leg+deposit)

def category(sale):
    gross=outcome(sale)
    if gross<=0:return 'flat',None
    cap=(gross-1)//(2*PER)
    require(outcome(sale,cap)>0 and outcome(sale,cap+1)<=0)
    code='tiny' if cap<LOW else 'switch' if cap<NORMAL else 'gain'
    return code,cap

def open_bound(sale,leg,d):
    if sale is None:return None
    outcome(sale,leg,d)
    cost=P*SCALE+(leg+d)*PER
    ok=420000*SCALE+5050000*PER<=820000*SCALE and cost<=820000*SCALE
    recover=20*(sale*SCALE-(leg+NORMAL)*PER)>=19*P*SCALE
    protected=20*(min(sale*SCALE,P*(SCALE//100)*97)-NORMAL*PER)>17*cost
    return ok and recover and protected

def validate(row,idx):
    require(0<=idx<len(TICKERS)and row['asset']==TICKERS[idx]and row['index']==idx and row['block']==idx//2)
    first=row['first'];sale=row['last'];stated=row['later_stated']
    require((sale is None)==(stated is None))
    require(row['lot']is not None or first is sale is None)
    require(type(row['paired'])is bool)
    a=row['first_end'];b=row['last_end']
    require((a is None)==(first is None)and (b is None)==(sale is None))
    require(row['paired']==(a is not None and b is not None and 1080<=b-a<=1320))
    require(row['public']['both']is None or type(row['public']['both'])is bool)
    require(type(row['scenarios'])is list and len(row['scenarios'])==10)
    for f,d in ((NORMAL,0),(LOW,0),(LOW,ONE)):
        match=[r for r in row['scenarios'] if (r['fee'],r['storage'])==(f,d)]
        require(len(match)==1)
        r=match[0]
        require(r['bounds']is open_bound(first,f,d))
        if sale is None:require(r['later_cents'] is None)
        else:require(Q(r['later_cents'])==Q(outcome(sale,f,d),SCALE*10000))
    if sale is not None:
        require(stated>=sale and outcome(stated)>=outcome(sale) and row['lot'] is not None)
        code,cap=category(sale)
        return dict(group=code,max_leg=None if cap is None else str(cap))
    return dict(group='absent',max_leg=None)

def aggregate(rows):
    bills=[validate(r,i) for i,r in enumerate(rows)]
    measured=[r for r in rows if r['last'] is not None]
    paired=[r for r in measured if r['paired']]
    opened=[r for r in paired if open_bound(r['first'],NORMAL,0)]
    def totals(records):
        out={k:0 for k in KEYS}
        for r in records:out[bills[r['index']]['group']]+=1
        def costs(fee):
            values=[outcome(r['last'],fee)for r in records]
            def money(v):return str(Q(v,SCALE*10000))
            return dict(positive=sum(v>0 for v in values),total=money(sum(values))if values else None,
                trimmed=money(sum(values)-max(values))if len(values)>1 else None)
        free,capped,ordinary=(costs(k)for k in (0,LOW,NORMAL))
        require(sum(out.values())==len(records) and out['gain']==ordinary['positive'])
        require(capped['positive']==out['switch']+out['gain'] and free['positive']==len(records)-out['flat'])
        marked=[r for r in records if bills[r['index']]['group']=='switch']
        illustrated=sum(outcome(r['later_stated'])<=0 for r in records)
        require(illustrated<=out['flat'])
        return dict(n=len(records),groups=out,free=free,low=capped,normal=ordinary,stated_flat=illustrated,
                    assets=len(set(r['asset']for r in marked)),periods=len(set(r['block']for r in marked)))
    flagged=[r for r in opened if bills[r['index']]['group']=='switch']
    extra=sum(open_bound(r['first'],LOW,ONE)and outcome(r['last'],LOW,ONE)>0 for r in flagged)
    passes=sum(r['public']['both']is True for r in flagged)
    missing=sum(r['public']['both']is None for r in flagged)
    windows=sorted(set(r['block']for r in opened))
    def ext(s):
        cash=[sum(outcome(r['last'],k) for r in s)for k in (0,LOW,NORMAL)]
        def money(v):return str(Q(v,SCALE*10000))if s else None
        return dict(n=len(s),free=money(cash[0]),low=money(cash[1]),normal=money(cash[2]))
    all_checks=ext(opened)
    omissions=[ext([r for r in opened if r['block']!=j])for j in range(6)]
    robust=None
    if len(rows)==len(TICKERS) and len(windows)>1:
        robust=Q(all_checks['normal'])<=0 and Q(all_checks['low'])>0 and all(Q(q['low'])>0 for q in omissions)
    counts=dict(no_lot=0,neither=0,first=0,later=0,both=0)
    for r in rows:
        key='no_lot'if r['lot']is None else 'both' if r['last']and r['first']else 'later'if r['last']else 'first'if r['first']else'neither'
        counts[key]+=1
    require(counts['both']+counts['later']==len(measured) and sum(counts.values())==len(rows))
    by_fee=[]
    for fee in (0,LOW,NORMAL):
        g=[r for r in rows if open_bound(r['first'],fee,0)]
        by_fee.append(dict(fee=fee,openings=len(g),followed=sum(r['last'] is not None for r in g)))
    ties=sum(outcome(r['last'],NORMAL)==0 for r in measured)
    return dict(blocks=windows,omit=omissions,sums=all_checks,stable=robust,complete=len(paired)==12 and len(windows)==6,
                availability=counts,opening=by_fee,ties=ties,count=len(rows),missing=len(rows)-len(measured),later=totals(measured),pairs=totals(paired),
                checked=totals(opened),one_account=extra,both_passed=passes,unobserved=missing,details=bills)
