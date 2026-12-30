"""Re-run just the synthetic fixture from before the PIP-197 code seal."""
from pathlib import Path
import ast
import hashlib
import json
import runpy
import sys


ROOT = Path(__file__).resolve().parent
ARCHIVED = ROOT / 'original.py'
CURRENT = ROOT.parent / 'audit.py'


def check(ok, msg):
    if not ok:
        raise AssertionError(msg)


def observed(file):
    module = runpy.run_path(str(file))
    checks = module['synthetic']
    run = module['execution']
    seen = []
    def capture(*args):
        seen.append(run(*args))
        return seen[-1]
    checks.__globals__['execution'] = capture
    try:
        checks()
    except ValueError as error:
        return str(error), list(seen[0])
    return None, list(seen[0])


def definitions(path):
    tree = ast.parse(path.read_bytes())
    return {fn.name:ast.dump(fn) for fn in tree.body if isinstance(fn, ast.FunctionDef)}


if __name__ == '__main__':
    check(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated and
          sys.flags.no_site,'Use Python 3.12 -B -I -S')
    correction = json.loads((ROOT/'Correction.json').read_bytes())
    initial = json.loads((ROOT/'Failure.json').read_bytes())
    check(correction['sha256']==initial['sha256']==hashlib.sha256(ARCHIVED.read_bytes()).hexdigest(),
          'changed fixture')
    check(observed(ARCHIVED)==(correction['failure'],correction['observed']), 'archived failure')
    check(observed(CURRENT)==(None,correction['expected']), 'fixture correction')
    check(correction['observed']!=initial['observed'], 'preserve discarded explanation')
    before,after = map(definitions,(ARCHIVED,CURRENT))
    check(set(before)==set(after),'function set')
    changed = {name for name in before if before[name]!=after[name]}
    check(changed=={'synthetic','main'},'unexpected historical function edit')
    print('Archived fixture reproduced. The corrected fixture passes. Accounting functions unchanged.')
