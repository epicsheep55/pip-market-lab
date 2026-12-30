"""Read-only delta check with independent in-memory JavaScript regressions."""
import sys,runpy,json,subprocess
from hashlib import sha256
from pathlib import Path
HERE=Path(__file__).resolve().parent
assert __debug__ and sys.version_info[:2]==(3,12)
g=runpy.run_path(str(HERE/'patch.py'))
candidate,diff=g['apply']()
assert candidate==(HERE/'stage'/g['APP']).read_bytes()
assert diff==(HERE/'app.diff').read_bytes()
assert sha256(candidate).hexdigest()=='ff309dcc6977b63a6fc20cbf8b740d7e85930ad53d7aedd3a7222ce81ed537b8'
trial=(g['TRIAL']/g['APP']).read_bytes()
marker=b"document.addEventListener('click'"
assert marker in candidate and candidate.partition(marker)[2]==trial.partition(marker)[2]
for owner in json.loads((HERE/'Owners.json').read_bytes()):
    assert (HERE/owner['file']).is_file()
for name,args in [('precision/impact.cjs',['--trial']),('precision/impact.cjs',[]),('critic/release.cjs',[])]:
    subprocess.run(['node',str(HERE/name),*args],check=True,timeout=15)
print('PASS verified trial delta, stable extraction boundary and unchanged startup code')
