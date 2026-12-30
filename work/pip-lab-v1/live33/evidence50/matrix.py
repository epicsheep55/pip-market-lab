"""PIP-460. Research handoff on invented normalized records only.

Input states are exercise conditions, never authentication. This module does
not contact the provider, read the scanner or update the actual score.
"""
from functools import cache
from hashlib import sha256
from pathlib import Path
from runpy import run_path

D=Path(__file__).resolve().parent
P=D.parents[1]/'progress50/evidence/round59'
PINS={'fiction.py':'17eab497ce229bdb76137a9b47de9cd901fe1e47f73d72e6ac256f04a00a91ab',
      'state.py':'dd040e525373e1f3a392d0acaa5ce1858ea8d35019b0c0ab52a6adb1f886b22f',
      'calculator/audit.py':'ff604b65ded0e299e722a0608a295029d7620b193233f3afbdd856cc56d471e7',
      'outliers/audit.py':'b1b8cb01a90aaf378ee92d784c84b17f2b4812c46f6cbc8f65b9fc26cdf02bce',
      'months/audit.py':'36227d13c01d72b5b4d17a0d9f8f87da7c44a6a2db5a8d418bc21ef7caa557e6',
      'fees/audit.py':'1d0c66e593f515c9cbc91ad400b02faa8b4a991009b8806f2f665c9fc2f9824f'}
for path,pin in PINS.items():
    if sha256((P/path).read_bytes()).hexdigest()!=pin:
        raise RuntimeError('PIP-425 source mismatch '+path)
LEGACY=run_path(str(P/'state.py'))
EXAMPLE=run_path(str(D/'fiction.py'))['inputs']
FIELDS=set(EXAMPLE())
LABELS={
 'source':('record','summary','probe'),
 'providers':('fresh','unknown','stale','outage'),
 'demand':('required','none','unknown'),
 'response':('usable','not_requested','skipped','timeout','rejected','one_way','stale','unknown')}
FLAGS=('retained','reviewed','market_review','pair_review','cost_review','earlier_pair')

@cache
def close_reader():
    return run_path(str(D/'controls/close.py'))['assess']

def out(stage=1,why='malformed',quote='unknown',close='withheld'):
    return dict(stage=stage,reason=why,quote_state=quote,close_state=close,
                mode='fictional',official=1,verified_trades=0,credit_added=0,
                trusted=False,ready=False,live_authority=False)

def quote_state(case):
    response=case['response']
    if case['demand']=='unknown':
        return 'demand_unknown'
    if case['demand']=='none':
        return 'not_needed' if response=='not_requested' else 'inconsistent'
    if response in ('skipped','not_requested'):
        return 'required_but_skipped'
    if response!='usable':
        return response
    # A status headline can disagree with the actual pair. Keep diagnosis separate
    # from risk approval, cost completeness and identity of the reviewer.
    x=case['receipt']
    try:
        if x['pair']['buy']['units_in']!=500000:
            return 'wrong_size'
        if not LEGACY['_validator']('months')(x):
            return 'time_invalid'
        return 'paired' if LEGACY['_valid'](x,1) else 'receipt_mismatch'
    except (KeyError,TypeError,ValueError,IndexError,OverflowError):
        return 'incomplete_pair'

def assess(case):
    try:
        if (type(case) is not dict or set(case)!=FIELDS or case['mode']!='fictional'
            or any(type(case[k]) is not str or case[k] not in choices for k,choices in LABELS.items())
            or any(type(case[k]) is not bool for k in FLAGS)):
            return out()
        q=quote_state(case)
        # Older valid observations do not replace the present response or absence.
        if case['source']!='record' or not (case['retained'] and case['reviewed']):
            return out(1,'unconfirmed_source','unconfirmed' if q=='paired' else q)
        if case['providers']!='fresh':
            return out(1,'provider_'+case['providers'],q)
        if case['demand']!='required':
            return out(1,q,q)
        x=case['receipt']
        if type(x) is not dict or not case['market_review']:
            return out(1,'market_unreviewed',q)
        notes=LEGACY['example_events'](x)
        if not case['pair_review'] or q!='paired':
            notes=notes[:1]
        elif not case['cost_review']:
            notes=notes[:2]
        stage=LEGACY['replay'](x,notes)['hypothetical']
        if stage==1:
            return out(1,'market_not_confirmed',q)
        if stage==2:
            return out(2,'pair_not_confirmed',q)
        if stage==3:
            return out(3,'cost_not_confirmed',q)
        try:
            close=close_reader()(case['paper'])
        except (KeyError,TypeError,ValueError,IndexError,OverflowError,RecursionError):
            close='withheld'
        return out(4,'fictional_market_only',q,close)
    except (KeyError,TypeError,ValueError,IndexError,OverflowError,RecursionError):
        return out()
