"""Read-only checker of the synthetic scenario API. No external data."""
from pathlib import Path
from hashlib import sha256
import json
import runpy
import sys

HERE=Path(__file__).resolve().parent
ESTIMATOR='36b5fa232624465f88a679fa358bd9fda7162b7724c98f5e19a30f571dc9cb31'
AUDIT='c20e86818ac9a0754b014fc10ad86d55bf4050a1c92ba9c298b28487bcf89431'


def render():
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)):
        raise SystemExit('Use Python 3.12 -B -I -S')
    fn=HERE.parent/'estimate.py'
    checker=HERE/'audit.py'
    assert sha256(fn.read_bytes()).hexdigest()==ESTIMATOR
    assert sha256(checker.read_bytes()).hexdigest()==AUDIT
    results=runpy.run_path(str(checker))['audit'](runpy.run_path(str(fn))['scenario'])
    assert (results['valid'],results['fields'],results['invalid'])==(1042,12504,44)
    doc=dict(estimate=ESTIMATOR,audit=AUDIT,verifier=sha256(Path(__file__).read_bytes()).hexdigest(),
             target='scenario',verified=True,checks=results,
             accounting='Exact USD fractions. Exclusive network modes, one charge per leg, deposit paid once, recovery only conditional, missing values retained.')
    return (json.dumps(doc,separators=(',',':'))+'\n').encode('ascii')


if __name__=='__main__':
    out=render()
    assert out==(HERE/'Check.json').read_bytes()
    print('Verified scenario audit',sha256(out).hexdigest())
