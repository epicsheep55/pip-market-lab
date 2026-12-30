"""Verify only local source, fixed output and synthetic checks. Does not launch a browser."""
from pathlib import Path
from hashlib import sha256
import json,runpy,sys
import unittest

HERE=Path(__file__).resolve().parent
assert __debug__ and sys.version_info[:2]==(3,12)
run=lambda name:runpy.run_path(str(HERE/name))
render=run('build.py')['render']
check=run('critic/review.py')['check']
page=(HERE/'PriceChecks.html').read_bytes()
assert page==render().encode() and check(page.decode())
cases=run('precision/test_aggregate.py')['AggregateContract']
result=unittest.TextTestRunner(verbosity=0).run(unittest.defaultTestLoader.loadTestsFromTestCase(cases))
assert result.wasSuccessful() and result.testsRun==6
run('critic/tests.py')
for n,r,q,p in [(0,0,0,0),(3,0,0,0),(2,2,1,0),(6,5,4,3)]:
    row=dict(cycle=17690,candidates=n,reports=r,checked=q,pairs=p)
    html=render(row)
    assert check(html,False)
    final=html.split('After release</p>')[-1].split('</article>')[0]
    assert f'Cycle {row["cycle"]}' in final and f'<dd>{r}/{n}</dd>' in final
    assert f'checked</dt><dd>{q}/{n}</dd>' in final and f'pairs</dt><dd>{p}</dd>' in final
for bad in [False,{},dict(row,pairs=6),dict(row,cycle=17683),dict(row,more='other')]:
    try:
        render(bad)
    except ValueError:
        continue
    raise AssertionError('Untrusted input accepted')
layout=json.loads((HERE/'Layout.json').read_bytes())
assert layout['sha256']==sha256(page).hexdigest()
assert not layout['external_requests'] and not layout['overflow_cases']
assert {(it['sample'],it['width']) for it in layout['layouts']}=={
    (k,w) for k in ('empty','skipped','failed','paired','pending') for w in (320,390,760,761,950,951,1280)}
assert all(it['columns']==(1 if it['width']<=760 else 3) for it in layout['layouts'])
for name in ['Desktop.png','Phone.png']:
    assert (HERE/name).read_bytes().startswith(b'\x89PNG')
for row in json.loads((HERE/'Owners.json').read_bytes()):
    assert (HERE/row['file']).is_file()
print('PASS 35 layouts, static template, four synthetic final states, no browser or network in verification')
