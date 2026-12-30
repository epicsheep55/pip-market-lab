"""Chart changes and coverage for every retained approval. No service or wallet access."""
from collections import Counter
from fractions import Fraction as F
from copy import deepcopy
import math

LIMITS={'quarter':(900,1800),'later':(2700,3300)}
SETUPS={'none':0,'target':298,'both':591}
RATES={'zero','below','small','p07','p2','p5','p10'}
GAINS={'p07','p2','p5','p10'}
MODES=('all','first','repeat')
def need(c):
    if not c:raise ValueError('unreconciled result')
def r(v):return F(str(v))
def real(v):return type(v)in (int,float) and math.isfinite(v) and v>0

def follow(records,a,lo,hi):
    if sum(b['at']==a['at'] for b in records)!=1:return 'tied_anchor',None
    if not a['clean']:return 'anchor_history',None
    b=next((b for b in records if lo<=r(b['at'])-r(a['at'])<=hi),None)
    if b is None:return 'absent',None
    if sum(row['at']==b['at']for row in records)!=1:return 'tied_later',None
    if b['cycle']<=a['cycle']:return 'cycle',None
    if not b['clean']:return 'later_history',None
    need(b['pool']==a['pool'])
    return 'paired',b

def mark(a,b):
    for q in a,b:
        v=q['observed']
        if not real(v['observed_at']) or not real(v['price']):return 'invalid'
        if not 0<=r(q['at'])-r(v['observed_at'])<=90:return 'age'
    if b['observed']['observed_at']<=a['at']:return 'unordered'
    change=(r(b['observed']['price'])/r(a['observed']['price'])-1)*1000
    if change<=0:return 'zero'if change==0 else 'below'
    return next((name for edge,name in ((100,'p10'),(50,'p5'),(20,'p2'),(7,'p07'))if change>=edge),'small')

def quantity(a,b):
    if a['quote_kind']!='bound':return 'anchor_quote'
    if b['quote_kind']!='bound':return 'later_quote'
    x,y=a['lot'],b['lot']
    if r(y['buy'])<=r(a['at']):return 'unordered'
    if x['scale'] is not None and y['scale'] is not None and x['scale']!=y['scale']:return 'scale'
    return ('more'if x['units']<y['units']else'same'if x['units']==y['units']else'partial')

def admission(prices,a,setup):
    if a['quote_kind']!='bound':return 'unpriced'
    if not prices.checked(a.get('proposed')):return 'outside'
    x=a['lot']
    need(x['entry']==a['proposed'] and not x['par'])
    opt=prices.arithmetic(a['proposed'],170,setup,x['price'])
    if opt['size']!=x['entry']:return 'different'
    debit=x['entry']*max(1,r(x['price']))
    charge=max(3000,r(x['cost']))
    spent=debit+charge+SETUPS[setup]*2575*F(60,1000)
    if spent>820000:return 'cost'
    limited=min(1,r(x['price']))
    if F(97,100)*limited*x['entry']<=F(85,100)*spent+3000:return 'ceiling'
    back=limited*x['proceeds']
    if back<F(95,100)*debit+charge+3000:return 'return'
    if back<=F(85,100)*spent+3000:return 'stop'
    return 'screen'

def compare(a,b,setup):
    x,y=a['lot'],b['lot']
    spent=max(1,r(x['price']))*x['entry']+max(3000,r(x['cost']))
    out=min(1,r(y['price']))*y['proceeds']-max(3000,r(y['cost']))
    return 'over'if out>spent+SETUPS[setup]*2575*F(60,1000)else'low'

def inspection(prices,a,b,reason,lo,hi):
    out=dict(match=reason,chart='unavailable',quantity='unavailable',decimals='unavailable',
             chart_time='unavailable',sale_time='unavailable')
    if b is not None:
        out['chart']=mark(a,b)
        if out['chart'] in RATES:
            in_band=lo<=r(b['observed']['observed_at'])-r(a['at'])<=hi
            out['chart_time']='inside'if in_band else'outside'
        out['quantity']=quantity(a,b)
        if out['quantity']in ('same','partial','more'):
            in_band=lo<=r(b['lot']['sale'])-r(a['at'])<=hi
            out['sale_time']='inside'if in_band else'outside'
            out['decimals']='missing' if None in (a['lot']['scale'],b['lot']['scale'])else'both'
    for setup in SETUPS:
        status=admission(prices,a,setup)
        cash='unavailable'
        if out['quantity']in ('same','partial'):
            cash=compare(a,b,setup)
        exact=(status=='screen'and out['quantity']=='same'and out['decimals']=='both')
        up=out['chart']in GAINS
        cross=('none' if not up else cash if exact else 'unmatched')
        out[setup]=dict(input=status,cash=cash,
                eligible=cash if status=='screen' else'unavailable',
                exact=cash if exact else 'unavailable',gain=cross)
    return out

def evaluate(prices,records,anchor,lo,hi):
    reason,b=follow(records,anchor,lo,hi)
    return inspection(prices,anchor,b,reason,lo,hi)

def distribution(values,field):
    return dict(Counter(q[field]for q in values))
def group(values):
    out={k:distribution(values,k) for k in ('match','chart','quantity','decimals','chart_time','sale_time')}
    for setup in SETUPS:
        rows=[v[setup] for v in values]
        out[setup]={k:distribution(rows,k)for k in ('input','cash','eligible','exact','gain')}
        out[setup]['lots']=dict(Counter(v['quantity']+'_'+v[setup]['cash']for v in values))
        out[setup]['matched_lots']=dict(Counter(v['quantity']+'_'+v[setup]['eligible']for v in values))
    return out

def summary(prices,visits,start,end,audit):
    picks=[]
    n=0
    for pool,rows in visits.items():
        seen=False
        for v in rows:
            if start<=v['at']<end:
                n+=1
                if v['approved']:
                    picks.append(('repeat'if seen else'first',rows,v))
                    seen=True
    out=dict(audit=dict(audit),entries=n,retained=sum(map(len,visits.values())),
             approvals=len(picks),pools=sum(m=='first'for m,rows,v in picks))
    for name,(lo,hi)in LIMITS.items():
        by={mode:[]for mode in MODES}
        destinations=Counter()
        for mode,records,a in picks:
            reason,b=follow(records,a,lo,hi)
            if b is not None:destinations[(b['pool'],b['at'],b['cycle'])]+=1
            study=inspection(prices,a,b,reason,lo,hi)
            by[mode].append(study);by['all'].append(study)
        out[name]={m:group(by[m])for m in MODES}
        out[name].update(endpoints=len(destinations),distinct=len({k[0] for k in destinations}),
                         largest=max(destinations.values(),default=0))
    return out

def plus(a,b):
    if type(a)is int and type(b)is int:return a+b
    need(type(a)is type(b)is dict)
    d=deepcopy(a)
    for k,y in b.items():
        if k=='largest':
            d[k]=max(d.get(k,0),y)
        else:
            d[k]=plus(d[k],y)if k in d else deepcopy(y)
    return d
