"""Compare independently counted rendered hourly values with the precomputed CSV tally."""
from pathlib import Path
import re,json,sys
from bisect import bisect_left,bisect_right

here=Path(__file__).resolve().parent
study=sys.argv[1] if len(sys.argv)>1 else 'b93e9646fb2d'
assert re.fullmatch('[a-f0-9]{12}',study)
truth=json.loads((here/'Bee-baselines.json').read_bytes())['series']
views=json.loads((here/f'Rendered-{study}.json').read_bytes())['summaries']
seen=set()
for x in views:
    if x['study']!='bees':
        continue
    k=x['period']
    seen.add(k)
    r=truth[k]
    cents=[int(re.search(r'\$([\d,]+\.\d\d)',text)[1].replace(',','').replace('.','')) for text in x['readings']]
    assert len(cents)==632 and cents[0]==r['first'] and cents[-1]==r['last']
    ordered=sorted(cents)
    assert ordered[-1]==r['peak'] and ordered[0]==r['trough']
    for key,origin in [('nominal',99900 if k=='total' else 33300),('first_mark',cents[0])]:
        expected=r[key]
        lo=bisect_left(ordered,origin)
        hi=bisect_right(ordered,origin)
        assert (lo,hi-lo,len(ordered)-hi)==(expected['below'],expected['equal'],expected['above'])
        assert ordered[-1]-origin==expected['peak_minus_base']
        assert cents[-1]-origin==expected['last_minus_base']
assert seen==set(truth)
print('4 series. 2,528 displayed marks match both baseline counts, extrema and endpoint differences.')
