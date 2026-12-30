"""Recreate two signed source versions in memory. No imports from the running application."""
from pathlib import Path
from hashlib import sha256
import ast
import copy
import json
import runpy
import subprocess

HERE = Path(__file__).resolve().parent
PREV = HERE.parent / 'visual'
TRIAL = HERE.parent / 'operator' / 'trial01'
BASE = json.loads((TRIAL.parent / 'Baseline.json').read_bytes())
DASH = TRIAL / 'dashboard'
JS = 'dashboard/web/app.js'
PY = 'dashboard/server.py'


def sha(raw):
    return sha256(raw).hexdigest()


def exercise():
    scripts = (DASH / 'web/app.js').read_bytes()
    server = (DASH / 'server.py').read_bytes()
    assert sha(scripts) == '1c69a2ec35495daf25c3835401976fdb05fc770be81417dcb9b35efc2ef57391'
    assert sha(server) == '2c02a8e050b4a10fd824c50569b0397421badf42a6b4ecdc4eb710ecf21507db'
    revert = runpy.run_path(str(PREV / 'stage.py'))['project']
    original_js = revert(scripts.decode(), (PREV / 'quote.js').read_text(encoding='utf8'), True)
    original_py = b''.join(row for num,row in enumerate(server.splitlines(True),1)
                           if num not in (19,252,253,261,262,263))
    assert sha(original_js.encode()) == BASE[JS] and sha(original_py) == BASE[PY]
    for dep in ('dashboard/health.py','agents/proof.py','core/models.py','agents/strength.py','core/limits.py'):
        assert sha((TRIAL / dep).read_bytes()) == BASE[dep]
    producer = runpy.run_path(str(PREV / 'precision/producer.py'))
    build = producer['build']
    g = build.__globals__
    g['STAGE'] = TRIAL
    pure = g['load']()
    earlier = {k:v for k,v in pure.items() if k not in ('timeout_detail','validated_monitor','_status')}
    old = [x for x in ast.parse(original_py).body if isinstance(x,ast.FunctionDef) and x.name == '_status']
    assert len(old) == 1
    exec(compile(ast.Module(old, type_ignores=[]), 'baseline/_status', 'exec'), earlier)
    scans = []
    def collect(row):
        scans.append(copy.deepcopy(row))
        return pure['_status'](row)
    g['load'] = lambda:{**pure, '_status':collect}
    refs = build()
    assert refs == json.loads((PREV / 'precision/Projection.json').read_bytes())
    assert len(scans) == len(refs) == 17
    checks = []
    for ref,row in zip(refs,scans,strict=True):
        older = copy.deepcopy(row)
        older.pop('quote_monitor')
        older['sources'].pop('RugCheck detail',None)
        for item in older['scans']:
            item.pop('quote_at',None)
            item.pop('exit_quote_at',None)
        invalid = copy.deepcopy(row)
        invalid['quote_monitor']['cycle'] -= 1
        for mode,public in [('old_api',earlier['_status'](row)),('old_scan',pure['_status'](older)),
                            ('invalid_monitor',pure['_status'](invalid)),('trial',pure['_status'](row))]:
            status={key:public[key] for key in ref['status'] if key in public}
            rows=[{k:r[k] for k in ('quote_status','quote_check','quote_coverage') if k in r} for r in public['scans']]
            assert rows == ref['rows']
            assert ('quote_monitor' in status) == (mode == 'trial')
            if mode == 'trial':
                assert status == ref['status']
            if mode in ('old_api','old_scan'):
                assert 'RugCheck detail' not in status['sources']
            checks.append(dict(ref, status=status, rows=rows, mode=mode))
    request = dict(old=original_js,trial=scripts.decode(),checks=checks)
    out=subprocess.run(['node',str(HERE / 'mixed.cjs')],input=json.dumps(request),check=True,
                       stdout=subprocess.PIPE,encoding='utf8',timeout=20)
    return json.loads(out.stdout)


if __name__ == '__main__':
    print(json.dumps(exercise(),indent=2,ensure_ascii=True))
