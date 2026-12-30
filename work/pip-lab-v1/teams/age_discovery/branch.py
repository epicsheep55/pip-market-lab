"""Clone a fixed trial to a new directory. Never modify the preceding trial."""
from pathlib import Path
import runpy, sys, json
HERE=Path(__file__).resolve().parent
m=runpy.run_path(str(HERE/'stage.py'))
put,get,sha=(m[k] for k in ('put','get','sha'))
prev,target,digest=sys.argv[1:]
assert prev in ('candidate','comparison','revision2','revision3')
assert target in ('comparison','comparison2','comparison3','revision2','revision3','revision4')
assert not (HERE/target).exists()
expected=get(HERE/prev/'Manifest.json')
assert sha(expected)==digest
copy=json.loads(expected)
runner=get(HERE/prev/'offline.py')
assert sha(runner)==m['OFF']
put(HERE/target/'offline.py',runner)
for name,h in copy.items():
    data=get(HERE/prev/'scratch'/name)
    assert sha(data)==h
    put(HERE/target/'scratch'/name,data)
