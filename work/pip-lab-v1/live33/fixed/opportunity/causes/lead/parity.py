"""Pin the staged gate, exercise its real Candidate, and compare ordered failures."""
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import runpy
import sys


HERE = Path(__file__).resolve().parent
STAGE = HERE.parents[2] / 'operator/trial03'
SOURCE = HERE.parent / 'safety_causes.py'


@contextmanager
def gate():
    manifest = STAGE.with_suffix('.json').read_bytes()
    assert sha256(manifest).hexdigest() == '0cd31789e02ca0b91632ead1fa7fa9c918ba423d8d8a282d56f06716bb5f11c6'
    names = json.loads(manifest)
    modules = ('core/__init__.py', 'core/limits.py', 'core/models.py', 'agents/__init__.py',
               'agents/common.py', 'agents/proof.py', 'agents/risk.py', 'core/pipeline.py')
    for name in modules:
        assert sha256((STAGE / name).read_bytes()).hexdigest() == names[name]
    assert 'if rug_issues(token, time.time()) or token.migration_verified is False:' in (
        STAGE / 'core/pipeline.py').read_text(encoding='utf-8-sig')
    def selected():
        return {k: v for k, v in sys.modules.items() if k.split('.')[0] in ('core', 'agents')}
    before = selected()
    for key in before:
        del sys.modules[key]
    sys.path.insert(0, str(STAGE))
    try:
        from agents.risk import rug_issues
        from core.models import Candidate
        assert all(Path(v.__file__).resolve().is_relative_to(STAGE) for v in selected().values())
        yield Candidate, rug_issues
    finally:
        sys.path.remove(str(STAGE))
        for key in selected():
            del sys.modules[key]
        sys.modules.update(before)


def previous():
    case = json.loads((HERE / 'second_case.json').read_bytes())
    content = SOURCE.read_bytes()
    for update in case['updates']:
        after = update['after'].encode()
        assert content.count(after) == 1
        content = content.replace(after, update['before'].encode())
    assert sha256(content).hexdigest() == case['sha256']
    return content


def first_case(mod):
    case = json.loads((HERE / 'first_case.json').read_bytes())
    content = previous()
    original = content.replace(case['revision'].encode(), case['restore'].encode())
    assert sha256(original).hexdigest() == case['sha256']
    old = {}
    exec(compile(original, '<first synthetic case>', 'exec'), old)
    assert old['_mint']('HTTP 429') == case['observed']
    assert mod['_mint']('HTTP 429') == case['expected']
    assert mod['_mint']('rate limited') == mod['Mint'].UNVERIFIED


def verify():
    module = runpy.run_path(str(SOURCE))
    first_case(module)
    bind, C = module['at_gate'], module['Cause']
    assert len(C.__members__) == len(C)
    now = 1000
    with gate() as (Candidate, rug):
        c = Candidate('', '', 1, now - 120, audit_at=now - 600, contract_safe=True,
                      mint_disabled=True, freeze_disabled=True, largest_pct=6, top10_pct=30,
                      lp_locked_pct=99, liquidity_usd=25000, age_minutes=10, migration_verified=True)
        changes = [
            ('audit_at', None, C.AUDIT_MISSING),
            ('observed_at', now - 121, C.MARKET_STALE),
            ('contract_safe', False, C.CONTRACT_BLOCKED),
            ('mint_disabled', None, C.MINT_AUTH_UNKNOWN),
            ('freeze_disabled', False, C.FREEZE_AUTH_BLOCKED),
            ('largest_pct', 12, C.LARGEST_HIGH),
            ('top10_pct', 49, C.TOP10_HIGH),
            ('lp_locked_pct', 98, C.LOCK_LOW),
            ('liquidity_usd', 24999, C.DEPTH_LOW),
            ('age_minutes', 9, C.AGE_LOW),
            ('dev_rugs', 1, C.DEPLOYER_RISK),
            ('migration_verified', False, C.MIGRATION_REJECTED),
        ]
        # Single-field reference outcomes stay in memory. No gate strings enter the diagnostic.
        labels = [rug(replace(c, **{name: value}), now) for name, value, _ in changes]
        assert list(map(len, labels)) == [1] * 11 + [0]
        verified = 0
        for bits in product((0, 1), repeat=len(changes)):
            edits = [row for row, bit in zip(changes, bits) if bit]
            token = replace(c, **{name: value for name, value, _ in edits})
            observed = rug(token, now)
            assert observed == [item for batch, bit in zip(labels, bits) if bit for item in batch]
            stopped = bool(observed or token.migration_verified is False)
            result = bind(token, now, issue_count=len(observed), stopped=stopped)
            assert result.issues == tuple(row[2] for row in edits)
            assert result.first is (edits[0][2] if edits else C.NONE)
            assert bool(result.evidence) is stopped
            assert bind(token, now, issue_count=len(observed), stopped=not stopped).first is C.UNAVAILABLE
            assert bind(token, now, issue_count=len(observed)+1, stopped=stopped).first is C.UNAVAILABLE
            verified += 1
        # Exercise the remaining independent relational check and maximum length.
        edits = {name: value for name, value, _ in changes}
        edits['top10_pct'] = 130
        maximum = replace(c, **edits)
        observed = rug(maximum, now)
        result = bind(maximum, now, issue_count=len(observed), stopped=True)
        assert len(observed) == 12 and len(result.issues) == 13
        assert result.issues[6:8] == (C.TOP10_UNVERIFIED, C.DISTRIBUTION_INCONSISTENT)
        assert result.issues[-1] is C.MIGRATION_REJECTED
        # Aggregate data and a wrong or late timestamp cannot fill a historical ledger.
        assert bind({}, now, issue_count=0, stopped=False).first is C.UNAVAILABLE
        assert bind(c, now + 1, issue_count=0, stopped=False).first is C.UNAVAILABLE
        assert bind(c, now, issue_count=False, stopped=False).first is C.UNAVAILABLE
        assert bind(c, now, issue_count=0, stopped=0).first is C.UNAVAILABLE
    return dict(gate_combinations=verified, count_or_verdict_disagreements=2 * verified,
                maximum_issue_count=len(result.issues), reserved_status_regression=True)


if __name__ == '__main__':
    print(json.dumps(verify(), sort_keys=True))
