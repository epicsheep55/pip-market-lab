"""Run synthetic regressions and reproduce the prerelease arithmetic receipt."""
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import synthetic as s
import verify as v


def proof():
    tests = unittest.defaultTestLoader.loadTestsFromTestCase(s.Witnesses)
    result = unittest.TextTestRunner(verbosity=0).run(tests)
    v.require(result.wasSuccessful() and not result.skipped and result.testsRun == 8, 'tests failed')
    lab = HERE.parents[1]
    pinned = [lab / 'settled_months' / 'Plan.md', lab / 'teams' / 'solana_range' / 'Plan.md',
              lab / 'teams' / 'solana_range' / 'Schema.md',
              HERE / 'verify.py', HERE / 'synthetic.py', HERE / 'proof.py']
    sources = {file.relative_to(lab).as_posix(): sha256(file.read_bytes()).hexdigest()
               for file in pinned}
    # All values below are small, dimensionless synthetic numbers.
    a, b = [0]*16, [0]*16
    a[0], a[5], b[5], b[14] = 10, -9, 6, -5
    digest, wins, summary = s.direct((a,b))
    v.require(digest == v.draws(8)[0], 'reference stream differs')
    invalid = [x-y for x,y in zip(summary[0]['ranks'], summary[1]['ranks'], strict=True)]
    v.require(invalid != summary[2]['ranks'], 'example does not distinguish ranks')
    return {'kind': 'synthetic only', 'checks_passed': result.testsRun, 'sources_sha256': sources,
            'ordered_draw_bytes_sha256': {str(n): v.draws(n)[0] for n in (8,16)},
            'synthetic_rank_example': {'A':a, 'B':b, 'ranks_A': summary[0]['ranks'],
                'ranks_B':summary[1]['ranks'], 'paired_A_minus_B': summary[2]['ranks'],
                'incorrect_subtraction_of_marginal_ranks':invalid, 'A_above_cash_and_B':wins}}


if __name__ == '__main__':
    payload = json.dumps(proof(), indent=2) + '\n'
    path = HERE / 'Synthetic.json'
    if path.exists():
        v.require(path.read_text(encoding='utf-8') == payload, 'synthetic receipt changed')
    else:
        path.write_text(payload, encoding='utf-8')
    print(payload, end='')
