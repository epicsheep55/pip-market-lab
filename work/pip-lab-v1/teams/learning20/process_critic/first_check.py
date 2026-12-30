"""Reproduce three failures of the lead's first guard against invented summaries."""
from hashlib import sha256
from pathlib import Path
import json
import runpy
import sys

HERE = Path(__file__).resolve().parent
EXPECTED = '28a52ba303e43af44ad2701cfad27048b3b52b2d83ab301cd1010c38f9802f68'


def audit():
    if sys.version_info[:2] != (3, 12):
        raise RuntimeError('requires Python 3.12')
    original = next(p for p in HERE.parent.rglob('*.py') if sha256(p.read_bytes()).hexdigest() == EXPECTED)
    guard = runpy.run_path(str(original))
    results = {}
    for label, change in (
        ('original_equal_passive_standard_and_stress', {}),
        ('passive_loss_exceeds_max_ticket_loss', {'passive': -9_000_000}),
        ('unchanged_loss_exceeds_entire_balance', {'unchanged': -9_000_000}),
        ('passive_improves_with_higher_charges', {'passive': 20_001}),
    ):
        plan, records, pin, review = guard['example']()
        records[0]['stress'].update(change)
        review['results_hash'] = guard['digest'](records)
        result = guard['assess'](plan, records, pin, review)
        if result != {'state': 'REVIEW_ONLY', 'reasons': [], 'live_authority': False}:
            raise RuntimeError('original counterexample did not reproduce')
        results[label] = {'synthetic_stress_mutation': change, 'observed': result, 'required': 'HOLD'}
    return {'original_sha256': EXPECTED,
            'scope': 'Synthetic seals only. Exposes an omitted consistency check, never live authority.',
            'cases': results}


if __name__ == '__main__':
    raw = (json.dumps(audit(), indent=2, sort_keys=True)+'\n').encode('ascii')
    target = HERE/'FirstCheck.json'
    if not target.exists():
        with target.open('xb') as out:
            out.write(raw)
    if target.read_bytes() != raw:
        raise RuntimeError('different first-check receipt')
    print('Original plus three synthetic contradictions reproduced')
