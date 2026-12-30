"""Separate public paper observations. Both methods always start with the same USDC."""
from fractions import Fraction as F
import sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
if not (HERE/'interior.py').exists():sys.path.insert(0,str(HERE.parent/'depth'))
import interior as base
from multi import path,require
from reprice import certify

ENTRY=723662
MAXIMUM=820000
LAMPORTS=50000
FEE_ONLY=F(LAMPORTS,1000)
CASE=('baseline','expanded')
BOUNDARY='boundary or more ticks needed'

def mark(view):
    row=view['pools']['WSOL-USDC']
    if view['bank']is None or view['clock']is None or row.get('ok')is not True:return None
    base.shape(row)
    require({row['t0'],row['t1']}=={'WSOL','USDC'},'incorrect market')
    scaled=F(row['sqrt'],base.Q)**2
    return 1000*(scaled if row['t0']=='WSOL'else 1/scaled)

def prices(a,b,atoms):
    diff=atoms-ENTRY
    result=dict(before=diff,net=None,fees=None,why=None)
    if a is None or b is None:return result|dict(why='missing SOL mark')
    both=(a+b)*FEE_ONLY
    if ENTRY+a*FEE_ONLY>MAXIMUM:return result|dict(why='entry exceeds cap')
    return result|dict(fees=str(both),net=str(diff-both))

def no(reason):return dict(available=False,reason=reason,legs=[])

def compare_leg(view,asset,style,source,quantity,reverse):
    if source=='baseline':
        orig=base.path(view,asset,style,reverse,quantity)
        for row in orig['legs']:row.update(method='baseline',crossed=0)
        return orig
    require(source=='expanded','unexpected method')
    return path(view,view['books'],asset,style,quantity,reverse)

def compare_path(a,b,asset,style,timed,source):
    buy=compare_leg(a,asset,style,source,ENTRY,False)
    if not buy['available']:sell=no('purchase unavailable')
    elif not timed:sell=no('time or slot unavailable')
    else:sell=compare_leg(b,asset,style,source,buy['atoms'],True)
    steps=sum(certify(v['pools'],v['books'],d['legs']) for v,d in [(a,buy),(b,sell)])
    extended=[leg for phase in (buy,sell)for leg in phase['legs'] if leg['method']=='extended']
    cost=prices(mark(a),mark(b),sell['atoms'])if sell['available'] else None
    return dict(buy=buy,sell=sell,cost=cost,stages=steps,extra_legs=len(extended),
                changes=sum(l['crossed']for l in extended),
                empty_steps=sum(l['crossed']==0 for l in extended),
                crossing_steps=sum(l['crossed']>0 for l in extended))

def consistent(left,right):
    require(right['legs'][:len(left['legs'])]==left['legs'],'different common steps')
    if left['available']:
        require(right['available'] and left['atoms']==right['atoms'] and
                len(left['legs'])==len(right['legs']),'different lot')
    elif left['reason']!=BOUNDARY:
        require(not right['available'] and right['reason']==left['reason'] and
            len(left['legs'])==len(right['legs']),'unexpected rescue')
    elif right['available'] or len(right['legs'])>len(left['legs']):
        require(right['legs'][len(left['legs'])]['method']=='extended','wrong method')

def match(a,b,asset,style,timed):
    original,extended=(compare_path(a,b,asset,style,timed,m)for m in CASE)
    consistent(original['buy'],extended['buy'])
    if original['buy']['available']:consistent(original['sell'],extended['sell'])
    if original['sell']['available']:
        require(original['cost']==extended['cost'],'price mismatch')
        status='unchanged'
    elif extended['sell']['available']:status='added'
    else:status='missing'
    return dict(asset=asset,style=style,category=status,baseline=original,expanded=extended)

def review(a,b):
    elapsed=None
    timed=False
    if a['bank'] is not None and b['bank'] is not None:
        elapsed=b['clock']-a['clock']
        timed=900<=elapsed<=1140 and a['bank']<b['bank']
    rows=[match(a,b,asset,style,timed)for asset in base.WATCH for style in ('direct','bridge')]
    count=aggregate(rows)
    return dict(open=a['slot'],close=b['slot'],seconds=elapsed,timed=timed,
          marks=[None if x is None else str(x)for x in (mark(a),mark(b))],rows=rows,counts=count)

def aggregate(rows):
    out={k:sum(r['category']==k for r in rows)for k in ('added','missing','unchanged')}
    require(sum(out.values())==len(rows),'categories')
    out.update(planned=len(rows))
    for item in rows:
        r=item['expanded']
        require(r['empty_steps']+r['crossing_steps']==r['extra_legs'],'extra legs')
        if item['category']=='added':require(r['extra_legs']>=1,'unexplained addition')
    added=[item['expanded'] for item in rows if item['category']=='added']
    out['gains']={
       'gap_only':sum(not r['crossing_steps'] for r in added),
       'crossings_only':sum(not r['empty_steps'] for r in added),
       'both':sum(min(r['crossing_steps'],r['empty_steps'])>0 for r in added)}
    require(sum(out['gains'].values())==out['added'],'mechanism')
    for k in CASE:
        included=[r[k]for r in rows]
        net=[F(r['cost']['net']) for r in included if r['cost']and r['cost']['net']is not None]
        out[k]=dict(
             buys=sum(r['buy']['available']for r in included),
             sales=sum(r['sell']['available']for r in included),
             moves=sum(r['stages']for r in included),
             extended=sum(r['extra_legs']for r in included),
             crossed=sum(r['changes']for r in included),
             net_known=len(net),positive=sum(v>0 for v in net))
    require(out['baseline']['sales']==out['unchanged']and
       out['expanded']['sales']==out['unchanged']+out['added'],'count')
    return out
