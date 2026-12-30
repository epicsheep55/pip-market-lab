"""Verify PIP-467 using only pinned public code fragments and synthetic inputs."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent


def check(condition, message):
    if not condition:
        raise ValueError(message)


def load(file):
    path = HERE / file
    check(0 < path.stat().st_size < 500_000, 'unexpected file length ' + file)
    return json.loads(path.read_bytes())


def module(file):
    return runpy.run_path(str(HERE / file))


def baseline():
    check(sys.version_info[:2]==(3,12) and __debug__, 'use Python 3.12 without optimization')
    check(module('matrix.py')['verify']()==21,'original matrix')
    main = module('monitor_cases.py')
    before = main['evaluate'](main['BASE']['reader']())
    check(before==load('Before.json') and len(before)==32 and len(main['verify_baseline']())==13,
          'frozen acceptance examples')
    checks = module('overlap/check_boundaries.py')['verify']()
    check(sum(checks.values())==109 and checks['leg_age']==1,'boundary tests')
    check(len(module('overlap/check_transitions.py')['verify']())==4,'publication transitions')
    check(module('overlap/check_producer_cases.py')['verify']()==dict(
        cases=18,rows=28,complete=12,expired=4,failed=11,skipped=5,vetoed_complete=1),'producer expectations')
    classes = module('overlap/check_classification.py')['verify']()
    check([len(classes[x]) for x in ('skipped','failed','complete','unknown')] == [6,6,1,3],
          'request classification')
    bridge = module('critic/check_bridge.py')['verify']()
    check(len(bridge['cases'])==8 and bridge['stub_calls']=={'health':7,'quote':6}, 'bridge')
    check(module('critic/compare.py')['verify']()==dict(
        match=24,false_positive=92,unspecified=2,malformed_positive=90), 'archived challenge')
    output = module('critic/public_fields.py')['verify']()
    check(output['fixtures']==17 and output['negative_control_caught'], 'public response handling')


def fingerprints(files):
    result = {}
    for file in files:
        p = HERE / file
        check(p.is_file() and 0 < p.stat().st_size < 500_000, 'unexpected proof ' + file)
        result[file] = sha256(p.read_bytes()).hexdigest()
    return result


def verify():
    check(sha256((HERE/'Original.json').read_bytes()).hexdigest()==
          '31771da8c372ec2411101384dfb5b25fc31872c772f7171fab8cfef5fc1bf4cd','original receipt')
    frozen = load('Original.json')
    check(fingerprints(frozen)==frozen, 'original evidence changed')
    updates = load('Sealed.json')
    check(fingerprints(updates)==updates,'staged evidence changed')
    owners = load('Owners.json')
    check(len(owners)==3 and len({r['task'] for r in owners})==3 and
          {r['id']:r['file'] for r in owners}=={
              'validation':'Review.md','overlap':'overlap/ProducerCases.md','critic':'critic/Cases.md'},
          'owner mismatch')
    baseline()
    check(module('integrated.py')['verify']()==32,'staged reader truth table')
    published = module('overlap/next/check_staged_producer.py')['verify']()
    challenge = module('overlap/next/check_integrated.py')['verify']()
    check(published['cases']==18 and challenge['missing_clocks']==challenge['companions']==4 and
          challenge['malformed_claims_rejected']==6,'staged monitor replay')
    review = module('critic/next/verify.py')['verify']()
    check(review['malformed_rejected']==103 and review['public']==17 and review['labels']==11 and
          review['declared_mismatch']=='equal_numeric_at' and review['transport']['matching']==9,
          'independent stage review')
    print('PIP-467 verified 32 diagnostic cases, 18 publications and 103 malformed records. Zero fresh sales.')


if __name__=='__main__':
    verify()
