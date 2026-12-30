"""Read-only offline review of fixed-route selection."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
EXPECTED = 'f7c1f39a7a3ce4cf516fc8c53899bf16d2f77b164d36a49291581ec38999b9da'


def verify():
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)):
        raise RuntimeError('Use Python 3.12 -B -I -S with assertions enabled')
    owners = json.loads((HERE / 'Owners.json').read_text(encoding='utf-8'))
    assert [o['id'] for o in owners] == ['challenge', 'reference', 'critic']
    for owner in owners:
        assert owner['task'] and (HERE / owner['file']).is_file()
    for doc in ('Review.md', 'Handoffs.md'):
        assert (HERE / doc).read_text(encoding='utf-8').strip()
    test = (HERE / 'portable/tests/test_reference_isolation.py').read_bytes()
    assert sha256(test).hexdigest() == '93460a9a35f7ac2d87f795d77c9fb76085246174f9f934979175cbda414dbc01'
    raw = (HERE / 'Results.json').read_bytes()
    assert sha256(raw).hexdigest() == EXPECTED
    replay = runpy.run_path(str(HERE / 'suite.py'))['verify']()
    assert raw == (json.dumps(replay, sort_keys=True, indent=2, ensure_ascii=True) + '\n').encode('ascii')
    counts = {k: len(replay['dispatch'][k]) for k in ('parity', 'positive_amounts', 'interrupted')}
    return dict(counts, panel=replay['panel']['adverse_rejected_before_callbacks'],
                replacements=replay['changes']['replacement_cases'], synthetic=True, fresh_sales=0)


if __name__ == '__main__':
    print(json.dumps(verify(), sort_keys=True))
