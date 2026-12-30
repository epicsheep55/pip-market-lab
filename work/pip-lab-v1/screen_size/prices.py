"""No orders. Whole settlement units and Decimal costs in millionths of a dollar."""
from decimal import Decimal as D,localcontext,ROUND_CEILING
from collections import Counter
import itertools
WIDTHS=(165,170)
SETUPS=('none','target','both')
TAGS=('first','approved','risk','quoted')
ASSUMPTIONS=tuple((str(width)+'_'+setup,width,setup)for width,setup in itertools.product(WIDTHS,SETUPS))
START=D('420000')
CAP=D('820000')
GAS=D('3000')
LAMP=D('.06')
def require(v):
    if not v:raise ValueError('invalid study input')
def ceil(x):return int(x.to_integral_value(rounding=ROUND_CEILING))
def checked(v):return type(v)is int and 420000<=v<=820000

def arithmetic(planned,width,created,rate):
    require(checked(planned)and type(width)is int and width in WIDTHS and created in SETUPS)
    require(isinstance(rate,D)and rate.is_finite()and D('.995')<=rate<=D('1.005'))
    with localcontext(prec=140):
        h=max(rate,D(1))
        l=min(rate,D(1))
        floor=ceil(START/l)
        unit=int(D(planned)/rate)
        assert floor*h+5050000*LAMP<=CAP
        size=min(int((CAP-GAS-5000000*LAMP)/h),max(unit,floor))
        ticket=(128+width)*2575
        bridge=293*2575
        measured=D(planned)>=(size+1)*rate
        if measured:
            size=min(int((CAP-GAS-(ticket+bridge)*LAMP)/h),max(unit,floor))
        rent={'none':0,'target':ticket,'both':ticket+bridge}[created]
        debit=size*h
        cost=debit+GAS+rent*LAMP
        require(START<=size<=CAP and size*rate>=START and cost<=CAP)
        net_limit=D('.85')*cost+GAS
        upper=D('.97')*size*l
        need95=ceil((D('.95')*debit+2*GAS)/l)
        stop=int(net_limit/l)+1
        return dict(size=size,measured=measured,ceiling=upper>net_limit,
                    standard=need95,strict=stop)

def quote_kind(raw,reader):
    e=raw.get('evidence')
    if reader['lot']is not None and 'amount' in raw:
        v=raw['amount']
        if type(v)not in(int,float)or not D(str(v)).is_finite()or D(str(v))*1000000!=reader['lot']['entry']:
            return 'conflict'
    if not isinstance(e,dict):return 'missing'
    if 'quote_usdc_price'not in e:return 'missing'
    if reader['lot']is None:return 'invalid' if reader['grade']!='no_full_quote'else 'unavailable'
    if e['quote_usdc_price']is None:return 'unbound'
    return 'bound'
def decorate(raw,item,assets):
    q=item(raw)
    q['quote_kind']=quote_kind(raw,q)
    q['denomination']=assets.get(q['pool'][2],'other')
    if q['denomination']=='other' and q['quote_kind']in ('bound','unbound'):
        q['quote_kind']='unsupported'
    return q

def status(q,rate,w,a,quote):
    fail=not checked(q.get('proposed'))
    if fail:return 'no_target'
    r=arithmetic(q['proposed'],w,a,rate)
    changed=r['size']!=q['proposed']
    if changed:
        return 'changed_mark_ok' if r['ceiling']else 'changed_stop'
    if not quote:
        return 'unchanged_mark_ok'if r['ceiling'] else 'unchanged_stop'
    lot=q['lot']
    require(lot['entry']==q['proposed'] and not lot['par'])
    # The sale quantity comes from this one public preview, never a scaled replacement.
    return 'same_'+('ok'if r['ceiling']else 'low')+'_'+(
        'yes' if lot['proceeds']>=r['standard'] else 'no')+'_'+(
        'yes' if lot['proceeds']>=r['strict'] else 'no')

def tier(x):
    if not checked(x):return 'unusable'
    return {420000:'low',620000:'middle',820000:'high'}.get(x,'other')
def cents(x):
    if not checked(x):return 'unusable'
    return 'c'+str(x//10000) if x%10000==0 else 'other'
def compact(seq):
    result=dict(anchors=len(seq),ticket=dict(Counter(tier(row.get('proposed'))for row,tie in seq)),
                cents=dict(Counter(cents(row.get('proposed'))for row,tie in seq)),
                availability=dict(Counter(row['quote_kind']for row,tie in seq)),
                recorded=dict(Counter('tie'if tie else 'history' if not row['clean'] else row['quote_kind']for row,tie in seq)),
                profiles={})
    for name,w,a in ASSUMPTIONS:
        par=Counter()
        records=Counter()
        unchanged=Counter()
        for q,tie in seq:
            first=status(q,D(1),w,a,False)
            par[first]+=1
            if first=='unchanged_mark_ok':unchanged[tier(q['proposed'])]+=1
            if tie or not q['clean'] or q['quote_kind']!='bound':continue
            records[status(q,q['lot']['price'],w,a,True)]+=1
        result['profiles'][name]=dict(parity=dict(par),fixed=dict(records),tickets_unchanged=dict(unchanged))
    return result

def count_groups(reader,visits,start,end,audit):
    anchors={name:[]for name in TAGS}
    times=[]
    approvals=0
    for rows in visits.values():
        selected={}
        t=Counter(r['at']for r in rows)
        last=0
        for row in rows:
            when=row['at']
            require(start<=when<end and when>=last)
            last=when
            times.append(when)
            approvals+=int(row['approved'])
            for k,test in [('first',True),('risk',len(row['yes'])>=7 and set(reader.VETOES)<=row['yes']),
                           ('approved',row['approved']),('quoted',row['lot']is not None)]:
                if test and k not in selected and (k!='quoted' or row['quote_kind']in ('bound','unbound')):selected[k]=row,t[when]!=1
        for k,z in selected.items(): anchors[k].append(z)
    stamps=[start]+sorted(times)+[end]
    gap=max(b-a for a,b in zip(stamps,stamps[1:]))
    return dict(scan=dict(periods=1,rows=len(times),pools=len(visits),approvals=approvals,
                          gap_ceiling=ceil(D(str(gap))),exclusions=dict(audit)),
                groups={k:compact(v)for k,v in anchors.items()},
                quoted_by_asset={den:compact([(q,t)for q,t in anchors['quoted'] if q['denomination']==den])
                                 for den in ['direct','wrapped']})
