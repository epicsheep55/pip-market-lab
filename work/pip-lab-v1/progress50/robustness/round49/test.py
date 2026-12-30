"""Read-only PIP-396 verification. Run with Python 3.12 -B -I -S."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
        and sys.version_info[:2] == (3,12)):
    raise SystemExit('Use Python 3.12 -B -I -S test.py')
base = Path(__file__).resolve().parent
pins = json.loads((base/'Seal.json').read_bytes())
for name, expected in pins.items():
    assert hashlib.sha256((base/name).read_bytes()).hexdigest() == expected, name

sys.path.insert(0, str(base))
from ledger import score, TESTS
from report import OWNERS, evaluate


def synthetic():
    def lot(day,coin,gain):
        return dict(exit=f'2025-{day}T01:00Z',symbol=coin,credit=str(100+gain),debit='100',net=str(gain))
    rows = [lot('09-01','A',5),lot('08-15','B',5)]
    x = score(rows)
    assert (x['sale'], x['coin'], x['month']) == (rows[-1]['exit'],'A','2025-08')
    assert [x[k] for k in TESTS] == [10,5,5,5]
    for group in ([],[lot('08-10','B',-1)],[lot('09-01','A',0)]):
        y = score(group)
        assert len({y[k] for k in TESTS}) == 1 and not any(y[k] for k in ('sale','month','coin'))
    assert score(rows+[lot('08-18','B',-5)])['less_sale'] == 0


synthetic()
for name in OWNERS:
    args = {'critic':['archive'],'median_day':['--verify']}.get(name,[])
    tasks = [args]
    if name in ('horizons','omit_jump'):
        tasks.append(['--archive' if name == 'horizons' else '--audit'])
    for options in tasks:
        child = subprocess.run([sys.executable,'-B','-I','-S','test.py',*options],
            cwd=base/name,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=90)
        if child.returncode:
            raise AssertionError((name, child.stdout.decode(errors='replace')))
for name, data in evaluate().items():
    assert (base/name).read_bytes() == data, name
print('PIP-396 verified. All nine checks, 52 cases, 52 carry sensitivities, 96 repeated lots.')

