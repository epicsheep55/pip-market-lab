"""Read-only verification for the first diagnostic and its twelve-slot report."""
from hashlib import sha256
from pathlib import Path
import json,runpy,sys,unittest

HERE=Path(__file__).resolve().parent
assert __debug__ and sys.version_info[:2]==(3,12)
load=lambda name:runpy.run_path(str(HERE/name))
read=lambda name:(HERE/name).read_bytes()
widths=(320,370,375,390,520,521,760,761,950,951,1000,1001,1280,1536)


def check_layout(prefix,samples):
    report=json.loads(read(prefix+'Layout.json'))
    assert report['sha256']==sha256(read(prefix+'PriceChecks.html')).hexdigest()
    assert report['external_requests']==report['overflow_cases']==0
    assert {(x['sample'],x['width']) for x in report['layouts']}=={(s,w) for s in samples for w in widths}
    assert all(x['columns']==(1 if x['width']<=760 else 3) for x in report['layouts'])


def first():
    orig=read('first/PriceChecks.html')
    assert sha256(orig).hexdigest()=='5dbc38661a01d784b13da8f302b5c0ef26a47c107ca77ac6f677b1efa9d0b4c9'
    assert load('build.py')['render']().encode()==orig
    assert load('precision/boundary.py')['check_binding'](orig.decode())
    assert load('critic/review.py')['check'](orig.decode())
    for name,cls,n in (('test_first','FirstContract',5),('test_boundary','Boundary',6)):
        tests=unittest.defaultTestLoader.loadTestsFromTestCase(load(f'precision/{name}.py')[cls])
        result=unittest.TextTestRunner(verbosity=0).run(tests)
        assert result.wasSuccessful() and result.testsRun==n
    for probe in ('attacks','boundary'):
        load('critic/'+probe+'.py')['run']()
    load('challenge.py')['adverse']()
    check_layout('first/',('first','synthetic'))
    print('PASS immutable first observation, independent caption and chronology checks')


def complete():
    first()
    verified=load('final.py')['compile_report']()
    assert read('PriceChecks.html')==verified.encode()
    assert sha256(verified.encode()).hexdigest()=='8b44b9750bd0d499ff21fda7db188f494ee88d71816c41815437e30ffc21b97e'
    for module in ('precision/final.py','critic/final.py'):
        assert load(module)['check'](verified)
    print('PASS two independent checks of the final display against public observations and replay')
    owners=json.loads(read('Owners.json'))
    assert [row['id'] for row in owners]==['visual','precision','critic']
    assert all((HERE/row['file']).is_file() for row in owners)
    check_layout('',('first','synthetic','final'))
    for preview in ('Desktop.png','Phone.png'):
        assert read(preview).startswith(b'\x89PNG')
    print('PASS final aggregate, original first retained, 42 offline layouts verified')


if __name__=='__main__':
    complete()
