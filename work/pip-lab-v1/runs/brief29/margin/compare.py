import json,sys
from decimal import Decimal as D, getcontext
from hashlib import sha256
from pathlib import Path
here=Path(__file__).resolve().parent
assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
assert sys.version_info[:2]==(3,12) and sys.argv[1:] in (['save'],['verify'])
getcontext().prec=64
files=[here/'Summary.json',here/'Lots.json',here.parents[2]/'teams/small_margin/Result.json']
def sha(file):
    assert file==file.resolve()
    return sha256(file.read_bytes()).hexdigest()
summary,active,ref=[json.loads(f.read_bytes()) for f in files]
assert sha(files[1])==summary['log'] and summary['code']==sha(here/'check.py')
assert set(active)==set(summary['costs'])==set(ref['cases'])=={'0','100','130','140','200','310','3100','6200'}
assert abs(D(ref['fixed_units_per_side'])-D(summary['fixed_size_dollars_per_side']))<D('1e-50')
totals={'rows':0,'passive':0,'cases':len(active),'closed_values':0}
for fee,trial in active.items():
    calc=summary['costs'][fee]
    other=ref['cases'][fee]
    assert other['unresolved'] is None and other['sol']['unresolved'] is None
    for a,b in (('sales','count'),('cash','cash'),('less_best','without_best'),('overlap','retained'),('changed','resized'),('best','best_gain')):
        assert D(calc[a])==D(other[b]),(fee,a)
    assert D(calc['passive'])==D(other['sol']['cash'])
    for group in ('active','passive'):
        expected=other if group=='active' else other['sol']
        assert len(trial[group])==expected['count']
        for row,check in zip(trial[group],expected['sales'],strict=True):
            assert len(row)==len(check)==12 and row[:5]==check[:5]
            assert list(map(D,row[5:]))==list(map(D,check[5:]))
            totals['rows']+=1
            totals['closed_values']+=12
            totals['passive']+=int(group=='passive')
out={'compared':totals,'source_hashes':[sha(f) for f in files],'review_code':sha(Path(__file__).resolve()),'max_absolute_error':'0'}
raw=(json.dumps(out,sort_keys=True,indent=2)+'\n').encode()
dest=here/'Agreement.json'
if sys.argv[1]=='save':
    with dest.open('xb')as f:f.write(raw)
assert dest.read_bytes()==raw
print(totals,sha(dest))
