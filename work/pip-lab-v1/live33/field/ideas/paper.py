"""Offline synthetic interface for a joined, sanitized review. No live inputs or decisions."""
from copy import deepcopy
from decimal import Decimal as D
from pathlib import Path
import runpy

CORE=runpy.run_path(str(Path(__file__).with_name('compare.py')))
COST=CORE['COST']
compare=CORE['compare']
integer=COST['integer']
FIELDS={'review','checked_at','fixed','fee_veto','other_clear','review_only',
        'upstream_verified','entry','reverse','price'}
ENTRY={'review','pool','raw','minimum','at','rate'}
REVERSE={'review','pool','raw','minimum','at'}
PRICE={'review','source','observed','received','server','age','low','high','usdc'}


def assess(r):
    """Opaque public review integers stand for unique generation/cycle/row joins.
    upstream_verified requires the original full route proof and a matched ballot.
    other_clear requires affirmative independent checks excluding the price test.
    This interface checks normalized fields. It cannot establish source authenticity.
    """
    if type(r) is not dict or r.keys()!=FIELDS:
        return 'unknown'
    e,b,p=r['entry'],r['reverse'],r['price']
    now=r['checked_at']
    if not (all(type(obj) is dict and obj.keys()==fields
                for obj,fields in ((e,ENTRY),(b,REVERSE),(p,PRICE)))
            and integer(r['review'],1) and integer(now,1)
            and all(integer(d['review'],1) and d['review']==r['review'] for d in (e,b,p))
            and r['review_only'] is True and r['upstream_verified'] is True
            and type(r['fixed']) is str and r['fixed'] in COST['FIXED']
            and type(r['fee_veto']) is bool and type(r['other_clear']) is bool
            and integer(e['pool'],1) and integer(b['pool'],1) and e['pool']==b['pool']
            and integer(e['minimum'],1) and integer(b['raw'],1) and e['minimum']==b['raw']
            and integer(p['received'],1,now)
            and integer(p['observed'],max(1,now-30),p['received'])):
        return 'unknown'
    pair=dict(complete=True,entry_raw=e['raw'],returned=b['minimum'],
              entry_at=e['at'],exit_at=b['at'],rate=e['rate'])
    for endpoint in ('low','high'):
        mark={k:p[k] for k in ('source','received','server','age','usdc')}
        mark['sol']=p[endpoint]
        if not COST['shadow'](now,pair,mark)['pair']:
            return 'unknown'
    if p['low']>p['high']:
        return 'unknown'
    if not r['fee_veto']:
        return 'no_fee_reason'
    if not r['other_clear']:
        return 'independent_blocker'
    diagnostic=compare(b['minimum'],e['rate'],r['fixed'],p['low'],p['high'])
    if diagnostic['fixed']>=0:
        return 'conflicting_reason'
    return diagnostic['outcome']


def sample():
    return dict(review=1,checked_at=1000,fixed='fixed_2c',fee_veto=True,
                other_clear=True,review_only=True,upstream_verified=True,
                entry=dict(review=1,pool=1,raw=500000,minimum=1000,at=992,rate=D(1)),
                reverse=dict(review=1,pool=1,raw=1000,minimum=490000,at=998),
                price=dict(review=1,source='Kraken',observed=985,received=990,
                           server=990,age=0,low=D(100),high=D(102),usdc=D(1)))


def examples():
    rows=[]
    for atoms in (515000,484999,485000,485200,490000):
        numeric=compare(atoms,D(1),'fixed_2c',D(100),D(102))
        rows.append({'atoms':atoms,**{k:str(v) for k,v in numeric.items()}})
    assert [r['outcome'] for r in rows]==['fixed_nonnegative','both_caps_short',
                                         'mixed','robust_difference','robust_difference']
    r=sample()
    assert assess(r)=='robust_difference'
    bad={'entry.review':2,'entry.raw':820000,'entry.minimum':999,
         'reverse.raw':1001,'reverse.pool':2,'reverse.review':2,'reverse.at':991,
         'reverse.minimum':False,'price.review':2,'price.source':'detached',
         'price.low':D(103),'price.high':D('NaN'),'price.usdc':D('1.001'),
         'price.observed':969,'price.received':993,'price.server':969,
         'price.age':21,'checked_at':997,'fixed':'cap_50k','upstream_verified':False,
         'review_only':False,'other_clear':None,'fee_veto':None,'price':None}
    for path,value in bad.items():
        d=deepcopy(r)
        child,_,name=path.rpartition('.')
        (d[child] if child else d)[name]=value
        assert assess(d)=='unknown',path
    missing=0
    for section in ('','entry','reverse','price'):
        for key in (r[section] if section else r):
            d=deepcopy(r)
            del (d[section] if section else d)[key]
            assert assess(d)=='unknown',(section,key)
            missing+=1
    assert assess(dict(r,fee_veto=False))=='no_fee_reason'
    assert assess(dict(r,other_clear=False))=='independent_blocker'
    assert assess(dict(r,reverse=dict(r['reverse'],minimum=515000)))=='conflicting_reason'
    assert assess(dict(r,reverse=dict(r['reverse'],minimum=485000)))=='mixed'
    assert assess(dict(r,price=dict(r['price'],observed=970,age=20)))=='robust_difference'
    r['entry']['at']=987
    r['price'].update(received=987,server=987)
    r['reverse']['at']=999
    assert assess(r)=='robust_difference'
    r['reverse']['at']=1000
    assert assess(r)=='unknown'
    return dict(synthetic=True,usd='margin over 95% of debit',at_par_fixed_2c_100_to_102=rows,
                invalid_values=len(bad),deleted_fields=missing,boundary_and_reason_cases=8)
