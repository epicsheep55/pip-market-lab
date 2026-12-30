"""Cross-check two separate archives. Python 3.12, offline, no app imports."""
import json
from itertools import product
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent


def check_bounds():
    overlap = runpy.run_path(str(HERE / 'lead/frontier.py'))['overlap']
    possible = runpy.run_path(str(HERE / 'critic/check.py'))['possible']
    # Every placement of two or three tags on a one-, two- or three-review screen.
    checked = 0
    for n, dimensions in product((1, 2, 3), (2, 3)):
        for counts in product(range(n + 1), repeat=dimensions):
            low, high = overlap(n, *counts)
            assert possible(n, *counts) == set(range(low, high + 1))
            checked += 1
    assert checked == 128


def verify():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    owners = json.loads((HERE / 'Owners.json').read_bytes())
    assert [(x['id'], x['file']) for x in owners] == [
        ('opportunity', 'lead/frontier.py'), ('months', 'months/verify.py'), ('critic', 'critic/check.py')]
    primary, other, challenge = (runpy.run_path(str(HERE / x['file']))['verify']() for x in owners)
    recent, earlier = primary['latest'], primary['earlier']
    check_bounds()
    for key in ('totals', 'safety_migration', 'checked_migration', 'safety_report',
                'safety_report_migration', 'by_cycle'):
        assert recent[key] == challenge[key], key
    assert challenge['anonymous_examples'] == [2, 1]
    assert other['later_aggregate_reviews'] == recent['totals']['reviews']
    assert other['all_reviews']['status'] == earlier['stops']
    assert other['first_market_reviews']['reviews'] == earlier['markets']
    only = other['safety_only']
    assert earlier['all_safety'] == dict(markets=only['markets'], reviews=only['reviews'],
                                          repeated=only['at_least_two_visits'])
    assert earlier['all_safety_all_migration'] == dict(
        markets=only['migration_always'], reviews=only['migration_always_reviews'],
        repeated=only['migration_always_at_least_two_visits'])
    assert other['chart_evidence'] is other['trade_evidence'] is other['cross_sample_identity'] is None
    return primary


if __name__ == '__main__':
    print(json.dumps(verify(), sort_keys=True))
