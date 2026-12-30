"""Read-only replay. Run under Python 3.12 with -B -I -S."""
import ast
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import runpy
from types import SimpleNamespace


HERE = Path(__file__).resolve().parent


def check_payload():
    path = HERE / 'safety_causes.py'
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == 'a4c0b3a9fcb4454fb4b9d5973c6c9e09a18194ca6731804d0fd4d36c2b7ade23'
    for node in ast.walk(ast.parse(raw)):
        assert not isinstance(node, ast.Import)
        if isinstance(node, ast.ImportFrom):
            assert node.module in ('enum', 'typing') and not node.level
    mod = runpy.run_path(str(path))
    # All text, identifiers and notes are disposable local sentinels.
    token = SimpleNamespace(audit_at=999, observed_at=999, mint_disabled=True,
        freeze_disabled=True, contract_safe=False, mint_check='unverified',
        largest_pct=4, top10_pct=25, lp_locked_pct=100, liquidity_usd=5, age_minutes=10,
        dev_rugs=None, dev_dumps=None, migration_verified=False,
        mint='DO_NOT_EXPORT', symbol='DO_NOT_EXPORT', notes=('DO_NOT_EXPORT',))
    out = mod['at_gate'](token, 1000, issue_count=2, stopped=True)
    assert json.loads(json.dumps(out, allow_nan=False)) == [21, [21, 43, 60], 7, 2, 2]
    token.contract_safe, token.mint_check = True, 'verified'
    out = mod['at_gate'](token, 1000, issue_count=1, stopped=True)
    assert json.loads(json.dumps(out, allow_nan=False)) == [43, [43, 60], 2, 1, 2]
    return sha256(raw).hexdigest()


def verify():
    if not __debug__:
        raise RuntimeError('Assertions must be enabled')
    owners = json.loads((HERE / 'Owners.json').read_bytes())
    assert [(x['id'], x['file']) for x in owners] == [
        ('opportunity', 'lead/parity.py'), ('months', 'months/verify.py'), ('critic', 'critic/check.py')]
    output = StringIO()
    with redirect_stdout(output), redirect_stderr(output):
        digest = check_payload()
        results = {x['id']: runpy.run_path(str(HERE / x['file']))['verify']() for x in owners}
    assert not output.getvalue()
    assert results['opportunity']['gate_combinations'] == 4096
    assert results['months']['indistinguishable_pairs'] == 2
    assert results['critic']['observations'] >= 233
    return dict(diagnostic_sha256=digest, checks=results)


if __name__ == '__main__':
    print(json.dumps(verify(), sort_keys=True))
