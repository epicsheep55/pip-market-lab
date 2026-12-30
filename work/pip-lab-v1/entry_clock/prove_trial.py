"""Prove the second run's single test fixture adjustment and the candidate source boundaries."""
from pathlib import Path
import difflib,json,hashlib,sys
from prepare import HERE,inputs,put,check
from diff import PREVIEW,sha,main as verify_first
TEST=HERE/'boundary2/scratch'
CHANGE='tests/test_balance_integration.py'
BASE='2efad14e12b0283e73c713d12ddc2aa55aa29e29398cf4a06c8d6a3a30ac09bb'
def review():
    verify_first()
    control=(HERE/'Candidate.json').read_bytes()
    check(sha(control)==BASE)
    first=json.loads(control)
    second={f.relative_to(TEST).as_posix():sha(f.read_bytes())for f in inputs(TEST)}
    check(set(first)==set(second) and {k for k in first if first[k]!=second[k]}=={CHANGE})
    original=(PREVIEW/CHANGE).read_bytes()
    needle=b'def prices(mints):'
    replacement=b'def prices(mints, *, entry=False):\n            self.assertIs(type(entry), bool)\n            if entry:\n                self.assertEqual(len(mints), 1)'
    check(original.count(needle)==1 and original.replace(needle,replacement)==(TEST/CHANGE).read_bytes())
    check((HERE/'offline.py').read_bytes().replace(b'(result.errors+result.failures)[:8]',b'(result.errors+result.failures)[:32]')==(TEST.parent/'offline.py').read_bytes())
    addition=''.join(difflib.unified_diff(original.decode().splitlines(True),(TEST/CHANGE).read_text('utf8').splitlines(True),'a/'+CHANGE,'b/'+CHANGE))
    patch=(HERE/'Candidate.diff').read_bytes()+addition.encode()
    encoded=(json.dumps(second,indent=2,sort_keys=True)+'\n').encode()
    put(HERE/'Trial-2.json',encoded)
    put(HERE/'Trial-2.diff',patch)
    put(HERE/'Trial-2-review.json',(json.dumps(dict(previous=BASE,aggregate=sha(encoded),patch=sha(patch),
        fixture=CHANGE,live_code_changes_from_previous_trial=0,runner=sha((TEST.parent/'offline.py').read_bytes())),indent=2)+'\n').encode())
    print(sha(encoded),sha(patch))
if __name__=='__main__':review()
