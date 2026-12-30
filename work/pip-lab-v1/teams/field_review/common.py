"""PIP-295 independent checks. All amounts stay integer millionths, including zero."""
from fractions import Fraction
import hashlib
import json
import re

U = 1_000_000
FEE = ('20', '50')
ARMS = ('core', 'broad', 'liquid')
CLOCKS = [f'{h:02d}40' for h in range(0,24,2)]
PAIRS = [a+'-'+b for a,b in zip(CLOCKS, CLOCKS[1:])]
SAFE = 2**53-1

def check(test, note):
    if not test:
        raise ValueError(note)

def eq(got, wanted, note):
    """Strict comparison keeps booleans distinct from monetary integers."""
    check(type(got) is type(wanted), note + ' type')
    if isinstance(wanted, dict):
        check(got.keys()==wanted.keys(), note+' fields')
        for k in wanted:
            eq(got[k], wanted[k], note+'.'+k)
    elif isinstance(wanted, list):
        check(len(got)==len(wanted), note+' size')
        for i, pair in enumerate(zip(got,wanted)):
            eq(*pair, note+'.'+str(i))
    else:
        check(got==wanted, note)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def fingerprint(value):
    return type(value) is str and re.fullmatch('[0-9a-f]{64}',value) is not None

def unique(pairs):
    out = dict(pairs)
    check(len(out)==len(pairs),'duplicate JSON field')
    return out

def invalid(_):
    raise ValueError('noninteger JSON number')

def decode(raw):
    return json.loads(raw, object_pairs_hook=unique, parse_float=invalid, parse_constant=invalid)

def usd(x):
    if x is None:
        return None
    check(type(x) is str and re.fullmatch(r'-?\d{1,10}\.\d{6}',x),'expected six-place USD string')
    return int(x.replace('.',''))

def rounded(total, parts, note):
    """Bound independent ties-to-even rounding of every term and the final total."""
    check(total is not None and all(v is not None for v in parts),note+' subtotal missing')
    check(abs(total-sum(parts))*2 <= len(parts)+1,note+' rounding')

def fixed(gross, net, count, b):
    """Gross and net rounded once. Express both with the $620 all-in principal restored."""
    if not count:
        eq((gross,net),(0,0),'idle amount')
        return
    price = count * 620 * U
    fee = int(b)
    check(abs((gross+price)*(10_000-fee) - (net+price)*(10_000+fee)) <= 10_000,
          'two-sided fee conversion')

def same(x,y,note):
    """Values inferred from quantities or fee rates can be fractions of one millionth."""
    check(abs(Fraction(x)-Fraction(y)) <= 1,note)

