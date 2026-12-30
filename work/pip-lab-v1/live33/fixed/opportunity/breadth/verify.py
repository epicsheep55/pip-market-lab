"""Verify archived candidate quality and timing, Python 3.12 -B -I -S."""
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent


def verify():
    if not __debug__:
        raise RuntimeError('Assertions are required')
    owners = json.loads((HERE / 'Owners.json').read_bytes())
    assert [(o['id'],o['file']) for o in owners] == [
        ('opportunity','lead/quality.py'), ('months','months/verify.py'), ('critic','critic/check.py')]
    lead, other, check = (runpy.run_path(str(HERE / o['file']))['verify']() for o in owners)
    totals = other['totals']
    for key, field in {'lookups':'requested', 'priced':'fresh', 'ranked':'supported',
                       'outside_support':'unsupported', 'active':'hint', 'inactive':'failed_active',
                       'unresolved':'active_unknown', 'canonical':'canonical'}.items():
        assert lead['supply'][key] == totals[field]
    assert lead['unselected']['active'] == totals['off_hint']
    assert lead['unselected']['active_ready'] == totals['off_hint_ready']
    assert lead['exclusions'] == dict(check['exclusions'], first=12)
    assert check['unseen_active_by_screen'] == lead['unseen_active']
    assert check['cold_start_minimum'] == lead['unselected']['short_history']
    assert check['movable'] == [[7,2]] and sum(lead['movable']) == totals['replaceable'] == 1
    assert check['admissible_pairs'] == totals['tier_fit'] == 0
    assert lead['distinct']['active'] == other['distinct']['hinted_pairs'] == 13
    assert lead['distinct']['selected'] == other['distinct']['selected_pairs'] == 12
    assert lead['chart_cohort']['pairs'] == other['distinct']['failed_before_any_hint'] == 11
    assert other['distinct']['first_failure_then_hint'] == [[5, 10]]
    assert other['zero_signatures'] == 5
    return lead


if __name__ == '__main__':
    print(json.dumps(verify(), sort_keys=True))
