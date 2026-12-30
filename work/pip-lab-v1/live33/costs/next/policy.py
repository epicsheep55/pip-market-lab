"""Read-only, targeted comparison. Never import or execute the inspected sources."""
import ast
from hashlib import sha256
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
BEFORE = LAB/'progress50/steps/screen/before'
RETRY = run_path(str(HERE.parent/'reversal/guard.py'))['check']
PARSER = 'data/entry_quotes.py'
FILES = ('agents/trade.py','agents/proof.py','core/models.py','core/limits.py',
         'core/portfolio.py','live/admission.py','core/evidence_status.py','core/pipeline.py',
         'data/route_preview.py',PARSER,'data/market_checks.py')


def sha(data):
    return sha256(data).hexdigest()


def parser_terms(text):
    tree = ast.parse(text)
    signatures = {}
    for target in ('_raw','enrich_quotes'):
        node, = (n for n in tree.body if getattr(n,'name',None)==target)
        signatures[target] = ast.dump(node)
    for name in ('_SLIP','_BATCH_SECONDS','_LEG_SECONDS'):
        val, = (n for n in tree.body if isinstance(n,ast.Assign)
                and any(getattr(t,'id',None)==name for t in n.targets))
        signatures[name] = ast.dump(val)
    leg, = (n for n in tree.body if getattr(n,'name',None)=='_leg')
    for name in ('out','minimum','bps'):
        val, = (n for n in leg.body if isinstance(n,ast.Assign)
                and any(getattr(t,'id',None)==name for t in n.targets))
        signatures[name] = ast.dump(val)
    for key,msg in [('min_bounds','invalid slippage threshold'),('asset_input','wrong asset or amount')]:
        stmt, = (n for n in leg.body if isinstance(n,ast.If) and any(
                 isinstance(x,ast.Constant) and x.value==msg for x in ast.walk(n)))
        signatures[key] = ast.dump(stmt)
    signatures['returns'] = [ast.dump(n) for n in leg.body if isinstance(n,ast.Return)]
    assert signatures['returns']
    return signatures


def report(folder):
    # All policy-bearing files except entry_quotes are held byte-identical.
    # market_checks is tracked for provenance only, not a gate attestation.
    rows = {}
    for name in FILES:
        a,b = (p.joinpath(name).read_bytes() for p in (BEFORE,folder))
        row = dict(before=sha(a),checked=sha(b),identical=(a==b))
        if name==PARSER:
            left,right = (v.decode('utf-8-sig') for v in (a,b))
            assert RETRY(left)
            row['same_terms'] = RETRY(right) and parser_terms(left)==parser_terms(right)
        elif name!='data/market_checks.py':
            row['same_terms'] = (a==b)
        rows[name] = row
    return rows


def tests():
    source = (BEFORE/PARSER).read_text(encoding='utf-8-sig')
    orig = parser_terms(source)
    assert RETRY(source)
    mutations = [
        ('_SLIP = 74','_SLIP = 75'),
        ('0 <= bps <= 75','0 <= bps <= 76'),
        ('minimum > out','minimum >= out'),
        ('out * 9_925','out * 9_924'),
        ('minimum = _raw(data.get("otherAmountThreshold"))','minimum = _raw(data.get("outAmount"))'),
        ('plan.amount)) * Decimal(".95")','plan.amount)) * Decimal(".94")'),
        ('2 * Decimal(str(gas))','1 * Decimal(str(gas))'),
        ('c.mint in (USDC, WSOL)','c.mint in (USDC,)'),
        ('return at, minimum, impact','return at, out, impact'),
        ('c.mint, USDC, tokens,','c.mint, USDC, tokens + 1,'),
    ]
    for old,new in mutations:
        assert old in source,old
        trial = source.replace(old,new)
        assert not RETRY(trial) or orig!=parser_terms(trial),old
    return len(mutations)
