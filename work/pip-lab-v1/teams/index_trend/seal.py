"""Bind offline rule and challenge evidence. The market study runs separately."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys

BASE = Path(__file__).resolve().parent
PRIMARY = ['Plan.md', 'Tests.md', 'rule.py', 'challenge.py',
           'independent/Plan.md', 'independent/Review.md', 'independent/Freeze.json',
           'independent/Match.json', 'independent/Release.json', 'independent/switch_limit.py',
           'independent/rule.py', 'independent/challenge.py']
DIAGNOSTIC = ['Ceiling.md', 'CeilingTests.md', 'ceiling.py', 'test_ceiling.py',
              'independent/ceiling/Plan.md', 'independent/ceiling/Review.md',
              'independent/ceiling/Seal.json', 'independent/ceiling/Agreement.json',
              'independent/ceiling/ceiling.py', 'independent/ceiling/challenge.py']


def require(condition, msg):
    if not condition:
        raise ValueError(msg)


def hash_file(path):
    require(path.is_file() and path.resolve() == path, 'incorrect path')
    return sha256(path.read_bytes()).hexdigest()


def evidence(part):
    files = PRIMARY if part == 'signal' else DIAGNOSTIC
    paths = {name: BASE/name for name in files + ['seal.py']}
    paths['../../multi_asset/Interface.md'] = BASE.parents[1]/'multi_asset'/'Interface.md'
    for p in paths.values():
        if p.suffix == '.md':
            for link in re.findall(r'\]\(([^)]+)\)', p.read_text(encoding='utf-8')):
                if not link.startswith('https://'):
                    require((p.parent / link).resolve().exists(), 'broken local link ' + link)
    return {k:hash_file(p) for k, p in paths.items()}


def run(command):
    result = subprocess.run([sys.executable, '-B', '-I', '-S', *command], cwd=BASE,
                            capture_output=True, text=True, check=True, timeout=60)
    return result.stdout


def report(part):
    before = evidence(part)
    if part == 'signal':
        run(['challenge.py'])
        outcome = json.loads(run(['independent/challenge.py','repeat']))
        extra = json.loads(run(['independent/switch_limit.py']))
        expect = json.loads((BASE/'independent/Match.json').read_bytes())
        require(before['rule.py'] == expect['lead_sha256'] and outcome == expect['run'], 'rule')
        require(before['independent/Freeze.json'] == expect['reference_sha256'], 'review')
        require(extra['examples']['199'] == 100, 'switch check')
        lead = 9
    else:
        run(['test_ceiling.py'])
        outcome = json.loads(run(['independent/ceiling/challenge.py','repeat']))
        expect = json.loads((BASE/'independent/ceiling/Agreement.json').read_bytes())
        require(before['ceiling.py'] == expect['lead'] and outcome == expect['synthetic'], 'ceiling')
        require(before['independent/ceiling/Seal.json'] == expect['method'], 'ceiling review')
        extra = {'scope':'monthly SPY and idle cash only, no external flows'}
        lead = 7
    require(expect['differences'] == 0 and before == evidence(part), 'inconsistent revision')
    return {'role':'operator input only', 'market_data': False, 'part':part, 'files':before,
            'lead_suites':lead, 'review':outcome, 'supplement':extra, 'differences':0}


if __name__ == '__main__':
    require(__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3,12), 'requires Python 3.12 -B -I -S')
    action, part = sys.argv[1:]
    require(action in ('seal', 'verify') and part in ('signal','ceiling'), 'choose stage')
    path = BASE/('Seal.json' if part == 'signal' else 'CeilingSeal.json')
    saved = None
    if action == 'verify':
        saved = json.loads(path.read_bytes())
        saved.pop('utc')
        require(saved['files'] == evidence(part), 'check the pinned files')
    result = report(part)
    if action == 'seal':
        result['utc'] = datetime.now(timezone.utc).isoformat()
        with path.open('xb') as stream:
            stream.write((json.dumps(result, sort_keys=True, indent=2)+'\n').encode('ascii'))
        require(json.loads(path.read_bytes()) == result, 'seal')
    else:
        require(result == saved, 'repeat')
    print(path.name, hash_file(path), len(result['files']), 'files', result['differences'], 'differences')
