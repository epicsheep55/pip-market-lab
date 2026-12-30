"""Reproduce v2, then adjust the second integration fixture in its own copy. No runtime files."""
from pathlib import Path
import difflib,json,hashlib,sys
from prepare import HERE,inputs,put,check
from diff import sha
from prove_trial import TEST as SOURCE,review as verify_second
TEST=HERE/'boundary3/scratch'
CHANGE='tests/test_mainnet_integration.py'
BASE='dd7ee0e103223e3c6f2262aae761bbd6b648e5bafe705f2b0d170abbdb1c4021'
def review(stage=False):
    verify_second()
    control=(HERE/'Trial-2.json').read_bytes()
    check(sha(control)==BASE)
    previous=json.loads(control)
    original=(SOURCE/CHANGE).read_bytes()
    needle=b'def prices(mints):'
    replacement=b'def prices(mints, *, entry=False):\n            self.assertIs(type(entry), bool)\n            if entry:\n                self.assertEqual(len(mints), 1)'
    check(original.count(needle)==1)
    if stage:
        put(TEST.parent/'offline.py',(SOURCE.parent/'offline.py').read_bytes())
        for file in inputs(SOURCE):
            name=file.relative_to(SOURCE).as_posix()
            check(name in previous and sha(file.read_bytes())==previous[name])
            put(TEST/name,original.replace(needle,replacement)if name==CHANGE else file.read_bytes())
    trial={f.relative_to(TEST).as_posix():sha(f.read_bytes())for f in inputs(TEST)}
    check(set(previous)==set(trial) and {k for k in previous if previous[k]!=trial[k]}=={CHANGE})
    check(original.replace(needle,replacement)==(TEST/CHANGE).read_bytes())
    check((SOURCE.parent/'offline.py').read_bytes()==(TEST.parent/'offline.py').read_bytes())
    addition=''.join(difflib.unified_diff(original.decode().splitlines(True),(TEST/CHANGE).read_text('utf8').splitlines(True),'a/'+CHANGE,'b/'+CHANGE))
    patch=(HERE/'Trial-2.diff').read_bytes()+addition.encode()
    encoded=(json.dumps(trial,indent=2,sort_keys=True)+'\n').encode()
    put(HERE/'Trial-3.json',encoded)
    put(HERE/'Trial-3.diff',patch)
    put(HERE/'Trial-3-review.json',(json.dumps(dict(previous=BASE,aggregate=sha(encoded),patch=sha(patch),
        fixture=CHANGE,live_code_changes_from_previous_trial=0,runner=sha((TEST.parent/'offline.py').read_bytes())),indent=2)+'\n').encode())
    print(sha(encoded),sha(patch))
if __name__=='__main__':review(sys.argv[1:]==['stage'])
