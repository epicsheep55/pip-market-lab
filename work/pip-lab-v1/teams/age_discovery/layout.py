"""Copy only pinned archived modules and the independent matrix to dedicated empty folders."""
from pathlib import Path
import runpy,sys,json
HERE=Path(__file__).resolve().parent
m=runpy.run_path(str(HERE/'stage.py'))
get,put,sha,source=(m[k] for k in ('get','put','sha','SOURCE'))
name,h=sys.argv[1:]
assert name in ('baseline','candidate','revision2','revision3','revision4')
base=source if name=='baseline' else HERE/name
manifest=get(base/('both.json' if name=='baseline' else 'Manifest.json'))
assert sha(manifest)==h
files=json.loads(manifest)
dest=HERE/'matrix'/name
assert not dest.exists()
runner=get(base/'offline.py')
assert sha(runner)==m['OFF']
put(dest/'offline.py',runner)
for k,digest in files.items():
    data=get(base/'scratch'/k)
    assert sha(data)==digest
    put(dest/'scratch'/k,data)
put(dest/'scratch/tests/test_age_matrix.py',get(HERE/'test_age_matrix.py'))
