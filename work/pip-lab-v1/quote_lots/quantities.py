"""Indicative quantity coverage, never usable by an execution path."""
from decimal import Decimal as D, localcontext, InvalidOperation, ROUND_CEILING
from collections import Counter,defaultdict
import math

def require(q,reason):
    if not q:raise ValueError(reason)
def price_number(x,minval,maxval):
    require(type(x)in(int,float)and math.isfinite(x)and minval<=x<=maxval,'number')
    return D(str(x))
def read_view(raw):
    e=raw['evidence']
    if e.get('quote_full')is not True or e.get('quote_status')!='verified':
        return 'no_full_quote',None
    try:
        p=raw['plan']
        require(e['pair']==e['quote_pool']and e['mint']==e['quote_mint_in_scope']and e['dex_id']=='pumpswap','binding')
        t=price_number(e['quote_at'],1,23_000_000_000)
        exit_time=price_number(e['exit_quote_at'],1,23_000_000_000)
        at=price_number(raw['at'],1,23_000_000_000)
        require(t<=exit_time<=at and exit_time-t<=12 and at-t<=60,'age')
        for k in ('entry_quote_raw','tokens_quote_raw','return_quote_raw'):
            require(type(e[k])is int and 0<e[k]<2**64,'units')
        amount=e['entry_quote_raw']
        require(price_number(p['amount'],.000001,2e13)*1000000==amount,'amount')
        require(price_number(e['impact_pct'],0,100)<=1,'impact')
        rate=e['quote_usdc_price']
        bound=price_number(rate,.995,1.005)if rate is not None else D(1)
        gas=price_number(p['gas_usd'],0,.10)*1000000
        scale=e.get('mint_decimals')
        require(scale is None or type(scale)is int and 0<=scale<=255,'scale')
        return 'usable',dict(buy=t,sale=exit_time,price=bound,par=rate is None,cost=gas,entry=amount,
                             scale=scale,units=e['tokens_quote_raw'],proceeds=e['return_quote_raw'])
    except (KeyError,ValueError,OverflowError,InvalidOperation,TypeError)as err:
        return str(err)if type(err)is ValueError and str(err)in ('binding','age','amount','units','number','impact','scale')else 'invalid',None

def relation(old,new):
    if new['units']>old['units']:return 'larger',None,None,None
    part='same'if new['units']==old['units']else 'smaller'
    with localcontext(prec=400):
        debit=max(D(1),old['price'])*old['entry']
        back=min(D(1),new['price'])*new['proceeds']
        gas=old['cost']+new['cost']
        capacity=420000<=old['entry']<=800000 and (debit+gas).to_integral_value(rounding=ROUND_CEILING)<=800000
        positive=back>debit+gas
        par='assumed'if old['par']or new['par']else 'bound'
        return part,capacity,positive,par

def principal(raw):
    try:
        safe=price_number(raw['plan']['amount'],.000001,2e13)*1000000
        return int(safe)if safe==int(safe) and 0<safe<2**64 else None
    except (TypeError,ValueError,OverflowError,InvalidOperation,KeyError):
        return None

def item(decode,v):
    q=decode(v)
    q['proposed']=principal(v)
    q['grade'],q['lot']=read_view(v)
    return q

def prepare(reader,rows,errors,start,end):
    """Match the frozen original history construction without reusing discarded rows."""
    key=lambda x:(x['cycle'],x['pool'][0])
    duplicate=Counter(map(key,rows))
    visits=defaultdict(list)
    memo=defaultdict(list)
    audit=errors.copy()
    for v in sorted(rows,key=lambda w:(w['at'],w['cycle'])):
        if duplicate[key(v)]!=1:
            audit['duplicate']+=1
            continue
        pool=v['pool']
        if start<=v['at']<end and v['market']:
            clean=reader.observe(v,memo[pool])['history_consistent']
            visits[pool].append(dict(v,clean=clean))
        elif start<=v['at']<end:audit['other_roster']+=1
        memo[pool].append(v['observed'])
    return visits,audit

def compare(records,anchor,lo,hi):
    diagnostics={}
    start=D(str(anchor['at']))
    def outcome(q):return dict(outcome=q,**diagnostics)
    if not anchor['clean']:return outcome('anchor_history')
    if anchor['lot']is None:return outcome('anchor_quote')
    if sum(t['at']==anchor['at']for t in records)!=1:return outcome('anchor_tie')
    first=next((z for z in records if lo<=D(str(z['at']))-start<=hi),None)
    if first is None:return outcome('absent')
    if sum(q['at']==first['at']for q in records)!=1:return outcome('later_tie')
    if first['cycle']<=anchor['cycle']:return outcome('cycle')
    if not first['clean']:return outcome('later_history')
    if first['lot']is None:return outcome('later_quote')
    new=first['lot'];old=anchor['lot']
    if new['buy']<=start:return outcome('unordered')
    if old.get('scale')is not None and new.get('scale')is not None and old['scale']!=new['scale']:
        return outcome('scale_mismatch')
    diagnostics.update(since_record=int(new['sale']-start),since_request=int(new['sale']-old['buy']))
    part,capacity,positive,par=relation(old,new)
    if part=='larger':return outcome(part)
    if not capacity:return outcome(part+'_outside')
    return outcome(part+'_'+par+('_covers'if positive else '_unproven'))

def choices(reader,rows,group,start):
    for q in rows:
        if q['at']>=start+3600:return None
        if group=='approved' and q['approved']:return q
        if group=='risk' and len(q['yes'])>=7 and set(reader.VETOES)<=q['yes']:return q
        if group=='quoted' and q['lot']is not None:return q

def duration(values):
    return dict(count=len(values),minimum=min(values,default=None),maximum=max(values,default=None),seconds=sum(values))

def categorize(sizes,raw):
    category='missing'if raw is None else 'small'if raw<420000 else 'large'if raw>800000 else 'range'
    sizes[category]+=1
    if category=='range':sizes['within_'+(str(raw//10000).zfill(2)if raw%10000==0 else 'other')]+=1

def measure(reader,visits,group,start):
    anchors=[];sizes=Counter();proposed=Counter();fails=Counter()
    for records in visits.values():
        q=choices(reader,records,group,start)
        if not q:continue
        anchors.append((records,q))
        x=q['lot']
        categorize(sizes,x['entry']if x else None)
        categorize(proposed,q.get('proposed'))
        for n in set(reader.NAMES)-q['yes']:fails[n]+=1
    intervals={}
    for label,lo,hi in (('quarter',900,1800),('late',2700,3300)):
        result=[compare(records,q,lo,hi)for records,q in anchors]
        intervals[label]=dict(attempts=len(result),counts=dict(Counter(v['outcome']for v in result)),
              since_record=duration([v['since_record']for v in result if 'since_record'in v]),
              since_request=duration([v['since_request']for v in result if 'since_request'in v]))
    return dict(anchors=len(anchors),approved=sum(v['approved']for r,v in anchors),profiles=dict(sizes),proposed=dict(proposed),
                history=sum(v['clean']for r,v in anchors),negative=dict(fails),checks=intervals)

