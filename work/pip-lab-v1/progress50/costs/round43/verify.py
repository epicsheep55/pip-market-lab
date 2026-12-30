"""Read-only PIP-376 verifier. Run with Python 3.12 -B -I -S."""
from datetime import datetime, UTC
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys


HERE=Path(__file__).resolve().parent
STEPS=HERE.parents[1]/'steps'
ROLES={'impulse':'source','breadth':'rates','reversal':'preflight','churn':'network',
       'separation':'setup','efficiency':'mathcheck','range_room':'disproof',
       'distance':'seal','critic':'challenge'}
SOURCES=('core/models.py core/pipeline.py core/limits.py core/voting_engine.py '
         'agents/common.py agents/trade.py agents/proof.py data/cost_preview.py '
         'data/entry_quotes.py live/admission.py live/preflight.py live/exchange.py '
         'live/session.py live/watch.py live/book.py live/routes.py live/tokens.py '
         'live/orders.py').split()


def encode(value):
    return (json.dumps(value,indent=2,sort_keys=True,allow_nan=False)+'\n').encode('ascii')


def digest(data):
    return sha256(data).hexdigest()


def manifest():
    if (not __debug__ or len(sys.argv)!=1 or sys.version_info[:2]!=(3,12)
            or not sys.flags.no_site or not sys.flags.isolated or not sys.dont_write_bytecode):
        raise SystemExit('Use Python 3.12 -B -I -S without optimization or additional arguments')
    files=['Plan.md','compare.py','verify.py','../../../fee_model/README.md']
    files += [f'{k}/{v}.py' for k,v in ROLES.items()]
    files += [f'{k}/Note.md' for k in ('breadth','impulse','reversal','churn','separation')]
    files += [f'../../steps/screen/strict/{n}' for n in SOURCES]
    files += [f'../../steps/{d}/{n}' for d,t in (
        ('window','Plan.md Attempt.json Rows.json Counts.json'),
        ('size','Plan.md Attempt.json Prices.json Rents.json')) for n in t.split()]
    return encode({name:digest((HERE/name).read_bytes()) for name in files})


def provenance():
    # Check the isolated static files specifically listed in the sanitized receipt.
    attempt=json.loads((STEPS/'window/Attempt.json').read_bytes())
    for n in ('agents/trade.py','core/models.py','agents/proof.py','core/pipeline.py'):
        assert digest((STEPS/'screen/strict'/n).read_bytes()) in attempt['underlying'],n
    size=STEPS/'size'
    rents=json.loads((size/'Rents.json').read_bytes())
    prices=json.loads((size/'Prices.json').read_bytes())
    assert prices['plan']==digest((size/'Plan.md').read_bytes())
    assert rents['attempt']==digest((size/'Attempt.json').read_bytes())
    def utc(s):
        return datetime.strptime(s,'%Y-%m-%d %H:%M:%S UTC').replace(tzinfo=UTC)
    received=utc(prices['received'])
    for r in rents['records']:
        assert received<=utc(r['started'])<=utc(r['received'])
        assert (utc(r['received'])-received).total_seconds()<=120
    assert prices['sol']['block']!=prices['usdc']['block']
    return int(received.timestamp())


def build():
    frozen=manifest()
    assert frozen==(HERE/'Frozen.json').read_bytes()
    origin=provenance()
    modules={k:run_path(str(HERE/k/(v+'.py'))) for k,v in ROLES.items()}
    lead=run_path(str(HERE/'compare.py'))
    tests={k:m['tests']() for k,m in modules.items()}
    tests['lead']=lead['controls']()
    assert all(type(n) is int and n>0 for n in tests.values())
    print('Controls',tests,sum(tests.values()),flush=True)
    result=lead['run'](STEPS,modules)
    row=modules['distance']['load'](STEPS)
    lag=Decimal(str(row['at']))-origin
    assert lag>30 and result['preserved']['reason']=='cost'
    result.update(frozen=digest(frozen),controls=tests,archived_price_age_seconds=str(lag))
    assert manifest()==frozen
    return encode(result)


if __name__=='__main__':
    raw=build()
    assert raw==(HERE/'Results.json').read_bytes()
    print('Results.json',digest(raw))
