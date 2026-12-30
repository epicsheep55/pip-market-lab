"""Read-only synthetic review by default. 'seal' creates the comparison once."""
import collections
import hashlib
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PINS = {
    'Method.json':'361a5e45aac9184c6b1785c286151a7234de7a773b563e02ed584df15035dbfc',
    'independent/Seal.json':'3d1adf9283fed635a68ffdcbbc8bba52212da88b760c0e92248142410c00a96e',
    'independent/Review.md':'6d9a051420ff09077a3512a0e4e8ab8c4c94dd953a5f4e7465acd9a04b0cb3ee',
    'independent/count_check.py':'463429a4c8f7a30bf43f7777bfbd17df6da4d7273946b42c78b44951db288703',
}


def require(b):
    if not b:
        raise ValueError('sector review failed')


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def sources():
    pins = PINS.copy()
    for key, val in PINS.items():
        require(sha(HERE/key) == val)
        if key.endswith('json'):
            m = json.loads((HERE/key).read_bytes())
            for path, pin in m['files'].items():
                require(sha((HERE/key).parent/path) == pin)
    for name in ('verify.py','Tests.md'):
        pins[name] = sha(HERE/name)
    return pins


def testfile(path):
    return subprocess.run([sys.executable,'-B','-I','-S',str(HERE/path)], check=True,
                          text=True,capture_output=True,timeout=65)


def crosscheck():
    pins = sources()
    log = testfile('test_rule.py')
    require('Ran 9 tests' in log.stderr and log.stderr.rstrip().endswith('OK'))
    indep = testfile('independent/count_check.py')
    observed = json.loads(indep.stdout.splitlines()[-1])
    require(observed == {'test_invalid_type':13, 'test_each_observation':1287})
    ref = runpy.run_path(str(HERE/'independent/rule.py'))
    test = runpy.run_path(str(HERE/'test_rule.py'))
    require(all(test['SOURCE'][x] == ref[x] for x in ('NAME', 'SYMBOLS')))
    comparisons = collections.Counter()
    accepted = hashlib.sha256()
    for item in test['valid_probes']():
        expected = test['oracle'](item)
        copy = item.copy()
        x = test['weights'](item)
        y = ref['weights'](item)
        require(x == y == expected and list(x) == list(y) and copy == item)
        require(all(type(t) is str and type(v) is int and v == 2500 for t,v in y.items()))
        comparisons[len(expected)] += 1
        accepted.update((json.dumps(x,sort_keys=True)+'\n').encode())
    rejected = 0
    for item in test['invalid_probes']():
        for run in (test['weights'],ref['weights']):
            try:
                run(item)
            except ValueError:
                continue
            raise ValueError('bad input was accepted')
        rejected += 1
    require(sum(comparisons.values()) == 3012 and len(comparisons)==5 and rejected == 243)
    require(sources()==pins)
    links = 0
    for f in ('Plan.md','Tests.md','independent/Review.md'):
        path = HERE/f
        for t in re.findall(r'\]\(([^)]+)\)',path.read_text(encoding='utf8')):
            if t.startswith('https://'):
                continue
            require((path.parent/t).is_file())
            links += 1
    return dict(task='PIP-228', inputs='synthetic', files=pins, local_links=links,
                selected_fund_counts=dict(comparisons), rejected=rejected,
                lead_tests=9, independent_tests=14, rejection_recount=observed,
                allocation_digest=accepted.hexdigest(), mismatches=0)


if __name__=='__main__':
    require(sys.version_info[:2] == (3,12) and __debug__ and sys.argv[1:] in ([],['seal']))
    data = crosscheck()
    result = (json.dumps(data,indent=2,sort_keys=True)+'\n').encode('ascii')
    file = HERE/'Agreement.json'
    if sys.argv[1:]:
        with file.open('xb') as stream:
            stream.write(result)
    require(file.read_bytes()==result)
    print(sha(file), data['selected_fund_counts'], 'invalid', data['rejected'])
