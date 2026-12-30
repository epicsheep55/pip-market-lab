"""PIP-425. In-memory rehearsal. No trust registry, intake, side effects or authorization.

A stage may be inspected independently. A hypothetical credit requires its entire
retained prefix in order. A receipt is bound to the as-of instant and all earlier
content. Checksums only detect accidental substitutions. A fabricated packet can
always be re-sealed. The actual counter therefore has no input-dependent branch.
"""
from pathlib import Path
from functools import cache
from hashlib import sha256
from runpy import run_path
import json

HERE = Path(__file__).resolve().parent
STAGES = ('market','pair','costs')
MARKS = ('fictional-selection','fictional-pair','fictional-costs')
REQUIRED = (('calculator',),('outliers','months'),('fees',))
BASE = run_path(str(HERE/'fiction.py'))['example']()

@cache
def _validator(owner):
    if owner not in ('calculator','outliers','months','fees'):
        raise ValueError('unknown validator')
    return run_path(str(HERE/owner/'audit.py'))['valid']

def _seal(case,index):
    fields=('mode','review')+STAGES[:index+1]
    packet=[index]+[[key,case.get(key)] for key in fields]
    return sha256(json.dumps(packet,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def example_events(case):
    """Illustrative review notes for one snapshot. Every author is imaginary."""
    return [dict(stage=stage,author=MARKS[i],digest=_seal(case,i),reviewed_at=case.get('review'))
            for i,stage in enumerate(STAGES)]

def _shape(value,template):
    if type(template) is dict:
        return (type(value) is dict and value.keys()==template.keys() and
                all(_shape(value[k],v) for k,v in template.items()))
    if type(template) is list:
        return (type(value) is list and len(value)>0 and all(_shape(z,template[0]) for z in value))
    if template is None:  # optional explicit expiry
        return value is None or type(value) is int and value>0
    return type(value) is type(template)

def _valid(case,i):
    key=STAGES[i]
    return (_shape(case.get(key),BASE[key]) and
            all(_validator(owner)(case) is True for owner in REQUIRED[i]))

def _out(count,reason):
    return dict(hypothetical=count,reason=reason,mode='fictional',official=1,official_credit=0,
                verified_trades=0,live_authority=False,trusted=False)

def replay(case, events):
    """No skipped state, no recovery from a failed prefix by appending another event."""
    if (type(case) is not dict or type(events) is not list or
            set(case)-set(BASE) or case.get('mode')!='fictional' or type(case.get('mode')) is not str
            or type(case.get('review')) is not int or case['review']<=0):
        return _out(1,'unsupported')
    for index,stage in enumerate(STAGES):
        if index>=len(events):
            return _out(1+index,'missing_'+stage+'_review')
        event=events[index]
        try:
            if not _valid(case,index):
                return _out(1+index,'incomplete_'+stage)
            expected=dict(stage=stage,author=MARKS[index],digest=_seal(case,index),reviewed_at=case['review'])
            if not _shape(event,expected) or event!=expected:
                return _out(1+index,'unbound_'+stage)
        except (TypeError,ValueError,KeyError,IndexError,OverflowError,RecursionError):
            return _out(1+index,'invalid_'+stage)
    return _out(4,'fictional_complete' if len(events)==3 else 'extra_event_refused')
