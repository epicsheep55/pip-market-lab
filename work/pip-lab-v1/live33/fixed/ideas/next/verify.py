"""Reproduce the isolated synthetic $8 check. No file writes or account state."""
from hashlib import sha256
from pathlib import Path
import json
from runpy import run_path
import sys

HERE=Path(__file__).resolve().parent


def read(s):
    return json.loads((HERE/s).read_bytes())


def digest(s):
    return sha256((HERE/s).read_bytes()).hexdigest()


def verify_sources():
    assert digest('Sources.json')=='8e65be4d6a950c2d1d8fb9fcbeeb0ca44241ec6e6928aba2b01078719b320a60'
    assert digest('Owners.json')=='6c5f53782a43e6475c6e33d34f5da3b523db27e00ea9d74f51e125d8043958eb'
    pins=read('Sources.json')
    for key,pin in pins.items():
        assert digest(key)==pin,key
    owners=read('Owners.json')
    assert [o['id'] for o in owners]==['ideas','residual','critic']
    assert all(set(o)=={'id','task','file'} and o['task'] and o['file'] in pins for o in owners)
    costs=read('../../costs/next/Release.json')['files']
    assert digest('../../costs/next/row.py')==costs['row.py']
    stage=read('../../../operator/trial02.json')
    for name in ('core/__init__.py','core/portfolio.py','core/storage.py','core/voting_engine.py',
                 'core/models.py','core/limits.py','agents/__init__.py','agents/proof.py',
                 'agents/common.py','agents/market.py','agents/registry.py','agents/risk.py',
                 'agents/trade.py','agents/strength.py','live/book.py','live/watch.py'):
        assert digest('../../../operator/trial02/'+name)==stage[name],name


def verify_case(module,method,result):
    doc=run_path(str(HERE/(module+'.py')))[method]()
    assert doc==read(result+'.json'),module
    return doc


def verify():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and
            sys.dont_write_bytecode and sys.flags.no_site):
        raise SystemExit('Use Python 3.12 -B -I -S')
    verify_sources()
    size=verify_case('residual/sizing','check','residual/Sizing')
    refusal=verify_case('residual/refusal','check','residual/Refusal')['result']
    bound=verify_case('lead/binding','compare','lead/Binding')
    cases=verify_case('lead/cases','explore','lead/Cases')
    critic=verify_case('critic/withhold','verify','critic/Withheld')
    assert size['matches_at_8_with_cash_at_least_80_cents']==0
    assert refusal['entry_raw']==bound['quote_raw']==500000
    assert refusal['yes']==critic['boundary']['reference_ceiling']==9
    assert bound['eligible_entries']==bound['eligible_sales']==cases['eligible_sales']==0
    assert all(not refusal[x] for x in ('entered','approved','faults','vetoes'))
    assert critic['accounting_only']['withheld_ledger']==cases['outcomes']['stop_sale_missing']['ledger']
    assert not any(n=='live' or n.startswith(('live.','data.')) for n in sys.modules)
    return '9/12 reference, 40c sized plan, zero entries, 14 accounting cases, 6 settlement checks'


if __name__=='__main__':
    print('PASS',verify())
