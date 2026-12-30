"""Read-only reproduction of the publication deadline proposal."""
import difflib
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]/'operator/trial01'
FILES = ('pipeline.patch','core/pipeline.py','core/quote_monitor.py','data/reference_deadline.py')
TESTS = ('pipeline_cases.py','overlap/expiry.py','overlap/late.py','overlap/compare.py',
         'critic/stall.py','critic/proposed.py')


def compute():
    if not __debug__:
        raise ValueError('Run with assertions enabled')
    original = (BASE/'core/pipeline.py').read_bytes()
    if sha256(original).hexdigest()!='617848dabbcc18ade1f42f8771e012c7ba5b50df305e52002235238b9542cc67':
        raise ValueError('Unexpected pipeline version')
    revised = (HERE/'core/pipeline.py').read_bytes()
    exact = ''.join(difflib.unified_diff(
        original.decode().splitlines(keepends=True),revised.decode().splitlines(keepends=True),
        'a/core/pipeline.py','b/core/pipeline.py'))
    if exact.encode() != (HERE/'pipeline.patch').read_bytes():
        raise ValueError('Pipeline diff changed')
    for name in FILES[1:]:
        compile((HERE/name).read_bytes(),name,'exec')
    result = {name:runpy.run_path(str(HERE/name))['verify']() for name in TESTS}
    result['sha256'] = {name:sha256((HERE/name).read_bytes()).hexdigest() for name in FILES}
    return json.loads(json.dumps(result,allow_nan=False))


def verify():
    data = compute()
    if data != json.loads((HERE/'Result.json').read_bytes()):
        raise ValueError('Receipt or proposal drift')
    return data['pipeline_cases.py']['selected']['publish_lag']


if __name__ == '__main__':
    print(verify())
