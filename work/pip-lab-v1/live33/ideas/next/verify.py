"""PIP-464 prospective checker. No network, environment, clock or input arguments."""
import contextlib
from decimal import Decimal as D
import hashlib
import io
import json
from pathlib import Path
import re
import runpy
import sys
import unittest

ROOT=Path(__file__).resolve().parent


def load(name):
    return json.loads((ROOT/name).read_bytes())


def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def unit_tests(name):
    module=runpy.run_path(str(ROOT/name))
    suite=unittest.TestSuite()
    for obj in module.values():
        if isinstance(obj,type) and issubclass(obj,unittest.TestCase):
            suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(obj))
    out=io.StringIO()
    result=unittest.TextTestRunner(stream=out).run(suite)
    assert result.wasSuccessful() and result.testsRun==8,out.getvalue()


def proofs():
    roster=load('Owners.json')
    assert len(roster)==len({r['id'] for r in roster})==len({r['file'] for r in roster})==3
    assert {r['id'] for r in roster}=={'ideas','residual','critic'}
    for r in roster:
        assert (ROOT/r['file']).is_file()
    for name in ('Review.md','Handoffs.md','Protocol.md','critic/Superseded.md','residual/Scope.md'):
        path=ROOT/name
        for target in re.findall(r'\]\(([^)]+)\)',path.read_text(encoding='utf8')):
            assert (path.parent/target).is_file(),(name,target)
    for name in ('residual/test_signal.py','residual/test_custody.py'):
        unit_tests(name)
    cases=('residual/verify.py','critic/test_endpoint.py','critic/test_books.py',
           'residual/prefix.py','critic/attack_calendar.py','critic/test_wrapper.py',
           'critic/test_receipts.py','residual/terminal.py','residual/calendar_check.py','fixtures.py')
    for name in cases:
        with contextlib.redirect_stdout(io.StringIO()):
            runpy.run_path(str(ROOT/name),run_name='__main__')
    fixture=load('Fixtures.json')
    assert fixture['artificial'] and not fixture['fresh_observations'] and not fixture['live_authority']
    assert fixture['synthetic_coverage']==124656
    for name,r in fixture['timelines'].items():
        assert r['reviews']==1456 and not r['withheld']
        assert r['result']['passed']==(name in ('regular','short'))
    outlier=fixture['timelines']['outlier']['result']
    assert outlier['counts']==[26]*4
    assert all(D(x)>0 for x in outlier['floors'])
    assert all(D(x)==D('-.071') for x in outlier['protected'])
    assert fixture['probes']['invalid']['withheld'] and fixture['probes']['invalid']['result'] is None
    wrapper=load('critic/WrapperTests.json')
    assert not wrapper['issues'] and wrapper['intact']=='fail'
    assert sum(v==['rejected','rejected'] for v in wrapper['cases'].values())==28
    contract=runpy.run_path(str(ROOT/'contract.py'))
    assert len(contract['JOURNAL'])==1458
    # A terminal report is incomplete without every decision receipt.
    for absent in ('review/0','review/8730','decisions','bookings'):
        partial={label:'seen' for label in contract['JOURNAL'] if label!=absent}
        try:
            contract['verify_export']({},partial,contract['seal'](partial))
        except ValueError as exc:
            assert str(exc)=='receipt coverage'
        else:
            raise AssertionError('Incomplete journal accepted')
    assert load('residual/Calendar.json')['receipts']==1458
    return len(cases)


def verify():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and len(sys.argv)==1):
        raise SystemExit('Use Python 3.12 -B -I -S live33/ideas/next/verify.py')
    pack=load('Release.json')
    assert pack['status']=='HOLD' and not pack['fresh_sales'] and not pack['authorized']
    for name,pin in pack['files'].items():
        assert fingerprint(ROOT/name)==pin,name
    count=proofs()
    print('PIP-464 prospective HOLD. Verified',count,'offline proofs and 16 unit checks.')
    print('Synthetic only. Four blocks, 1,456 paired reviews. No authorized start or fresh sales.')


if __name__=='__main__':
    verify()
