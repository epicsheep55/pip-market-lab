"""Verify the six offline browser receipts against a specific HTML release."""
from hashlib import sha256
from pathlib import Path
import json
import sys

here = Path(__file__).resolve().parent
digest = sha256(Path(sys.argv[1]).read_bytes()).hexdigest()
names = sys.argv[2:8]
assert len(names) == 6
receipts = {n: (here / f'{n}.json').read_bytes() for n in names}
records = [json.loads(r) for r in receipts.values()]
assert all(r['sha256'] == digest for r in records)
sweep, direct, exits, preview, keys, fees = records
assert sweep['checked'] == 600 and len(sweep['widths']) == 25 and sweep['errors'] == 0
assert all(not r['overflow'] and not r['overlap'] and not r['under24'] and not r['shortSelect'] and not r['mismatched'] for r in sweep['widths'])
assert not direct['failures'] and len(direct['profiles']) == 4
for profile in direct['profiles']:
    assert profile['initial']['hash'] == '#bees' and profile['initial']['study'] == 'bees'
    assert profile['expanded'] and not profile['requests'] and not profile['errors']
    assert len({(s['series'],s['rule']) for s in profile['states']}) == 16
    assert {(s['series'],s['rule']) for s in profile['states'] if s['unknown']} == {
        ('total','fixed_5'),('breezy','fixed_2'),('breezy','fixed_5'),('bizzy','fixed_5')}
    assert all(r['count'] == 1 and r['exposed'] and not r['clip'] and not r['overflow'] for r in profile['states'])
    if not profile['touch']:
        assert all(r['focus'] and r['visible'] for r in profile['states'])
assert not exits['failures'] and len(exits['widths']) == 38 and exits['cases'] == 608
assert all(not x['overflow'] and not x['issues'] and x['missing']==4 for x in exits['widths'])
assert not preview['failures'] and not preview['review'] and len(preview['profiles']) == 4
assert all(not p['errors'] and not p['blocked'] and len(p['states']) == 5 for p in preview['profiles'])
samples = [s['text'] for p in preview['profiles'] for s in p['states'] if 'text' in s]
assert all(s['lowCount']==0 and not s['skipped'] for s in samples)
assert sum(len(p['cases']) for p in keys['profiles']) == 12
assert all([r['selected'] for r in p['states']]==['standard','stress','standard'] for p in fees['profiles'])
assert [gap['hours'] for gap in fees['profiles'][0]['gaps']] == ['15','76']
summary = dict(html_sha256=digest, receipt_sha256={n:sha256(r).hexdigest() for n,r in receipts.items()},
               original_states=sweep['checked'],exit_states=exits['cases'],
               direct_states=sum(len(p['states']) for p in direct['profiles']),
               text_lines=sum(s['sampled'] for s in samples),minimum_contrast=min(s['worst']['ratio'] for s in samples))
with (here / sys.argv[8]).open('x',encoding='utf-8') as file:
    json.dump(summary,file,indent=2)
    file.write('\n')
print(json.dumps(summary))
