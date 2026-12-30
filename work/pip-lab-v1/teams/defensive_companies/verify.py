"""Verify the local evidence and shared synthetic test. No market inputs."""
from pathlib import Path
import ast
import sys
import json
import re
import hashlib
import subprocess

HERE = Path(__file__).resolve().parent
def digest(file):
    return hashlib.sha256((HERE / file).read_bytes()).hexdigest()

def encode(data):
    return (json.dumps(data, sort_keys=True, indent=2) + '\n').encode('ascii')

def main(stage):
    assert stage in ('seal', 'check')
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    assert sys.version_info[:3] == (3,12,16)
    locks = {'Freeze.json': '893a02c11313c6817c0e995537a54fdb48197126ddecf9347f93b54b0d0ee4f6',
             'independent/Seal.json': '79455ca3a3b14f973dff75d91441415b236b2b153400aec79742f7c00e4ac583',
             'Agreement.json':'efd961a4fa0972b4adf23e1a4627f31f7d95fc7b7e2aa8198aeadf30923ecf88'}
    for file,pin in locks.items():
        assert digest(file) == pin
    lead = json.loads((HERE/'Freeze.json').read_bytes())
    reviewer = json.loads((HERE/'independent/Seal.json').read_bytes())
    evidence = dict(locks)
    evidence.update(lead['files'])
    evidence.update({'independent/'+n:s for n,s in reviewer.items()})
    evidence.update({n:digest(n) for n in ('Tests.md','verify.py')})
    for f,pin in evidence.items():
        assert digest(f) == pin, f
    for name in ('rule.py','independent/rule.py'):
        p = (HERE/name).read_text(encoding='utf8')
        assert len(p.splitlines()) < 150
        tree = ast.parse(p)
        for node in ast.walk(tree):
            assert not isinstance(node, (ast.Import,ast.Global,ast.Nonlocal))
            if isinstance(node,ast.ImportFrom): assert node.module in ('math','decimal','statistics')
    links = 0
    target = HERE/'Release.json'
    for name in sorted(x for x in evidence if x.endswith('.md')):
        doc = HERE/name
        for rel in re.findall(r'\]\(([^)]+)\)',doc.read_text(encoding='utf8')):
            dest = (doc.parent / rel).resolve()
            assert dest.is_relative_to(HERE.parents[1])
            assert dest.is_file() or (dest == target and stage == 'seal'), rel
            links += 1
    subprocess.run([sys.executable, '-B','-I','-S', str(HERE/'independent/challenge.py'),'check'],check=True)
    sys.path.insert(0,str(HERE))
    import challenges
    results = challenges.run(True)
    assert encode(results) == (HERE/'Agreement.json').read_bytes()
    assert results['scenario_input_sha256'] == lead['scenario_input_sha256']
    assert sum(results['comparisons'].values()) == 4942
    assert json.loads((HERE/'independent/Challenge.json').read_bytes())['total']==2474
    obj = dict(task='PIP-235',owner='creative_defense',reviewer='creative_defense/independent',
               coverage='synthetic comparisons only',shared=4942,independent=2474,real_observations=0,
               files=evidence,checked_links=links)
    for f,pin in evidence.items(): assert digest(f) == pin
    if stage == 'seal':
        with target.open('xb') as stream: stream.write(encode(obj))
    assert target.read_bytes() == encode(obj)
    print('PIP-235', stage, len(evidence), 'files',links,'links',digest('Release.json'))

if __name__=='__main__':
    if not __debug__ or len(sys.argv)!=2: raise SystemExit('Use seal once or check')
    main(sys.argv[1])
