"""Money labels for inert dictionaries only. No file reader or data collector."""
from pathlib import Path
from runpy import run_path

FIELDS = run_path(str(Path(__file__).resolve().parent/'reversal/fields.py'))['extract']
SIZES = ('500000','820000')


def _empty():
    return dict(status='withheld',buckets=None,verified_trades=0,live_authority=False)


def _sign(n):
    return 'negative' if n<0 else 'positive' if n>0 else 'zero'


def _labels(row):
    if (type(row) is not dict or 'cost_preview' in row
            or any(type(row.get(k)) is not str or row[k] not in expected for k,expected in (
                ('mode',('live',)),('source',('live',)),('event',('skip','approval')),
                ('quote_status',('Two-way quote checked',))))):
        raise ValueError('Outside the reference scan fixture scope')
    data = FIELDS(row)
    p,back,gas = data['principal'],data['back'],data['gas']
    if type(p) is not int or str(p) not in SIZES or data['rate'] is not None:
        raise ValueError('Unsupported valuation')
    cost95,cash = None,None
    if gas is not None:
        if type(gas) is not int or (gas!=20000 and not (gas==30000 and p==500000)):
            raise ValueError('Unsupported reference fee')
        net = back-2*gas
        cost95 = 'meets' if net*100>=95*p else 'misses'
        cash = _sign(net-p)
    return str(p),dict(gross_gap=_sign(back-p),modeled_95=cost95,modeled_cash=cash,
                       impact_ok=data['impact_ok'],actual_fees=None,spread=None,rent=None,realized=None)


def _merge(left,right):
    if left is None:
        return right
    for key in ('gross_gap','modeled_95','modeled_cash'):
        a,b = left[key],right[key]
        if a is None or b is None:
            left[key] = None
        elif a!=b:
            left[key] = 'mixed'
    left['impact_ok'] = left['impact_ok'] and right['impact_ok']
    return left


def aggregate(rows,*,independently_checked=False):
    """The boolean represents a fixture precondition. It never authenticates a pair.

    Supply an already selected, completed-pair fixture batch only. The 1,024-row
    bound is a test-harness resource limit. No receipt or usable trade is emitted.
    """
    if independently_checked is not True or type(rows) not in (tuple,list) or not 1<=len(rows)<=1024:
        return _empty()
    buckets = dict.fromkeys(SIZES)
    try:
        for row in rows:
            key,item = _labels(row)
            buckets[key] = _merge(buckets[key],item)
    except (ValueError,TypeError,KeyError,ArithmeticError):
        return _empty()
    return dict(status='synthetic',buckets=buckets,verified_trades=0,live_authority=False)
