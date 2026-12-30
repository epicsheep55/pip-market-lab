"""PIP-490. Offline replay of the sealed comparison and independent checks."""
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent


def verify():
    if not __debug__:
        raise RuntimeError('Assertions must be enabled')
    owners = json.loads((HERE / 'Owners.json').read_bytes())
    assert [(x['id'], x['file']) for x in owners] == [
        ('opportunity', 'lead/ledger.py'), ('months', 'months/verify.py'), ('critic', 'critic/check.py')]
    primary, coverage, challenge = [runpy.run_path(str(HERE / x['file']))['verify']() for x in owners]
    assert primary['reasons'] == coverage['outcomes'] == challenge['outcomes']
    assert primary['unselected'] == challenge['unselected'] == 637
    assert primary['unseen_through'] == challenge['unseen_through_screen_lower'] == 607
    assert [primary['repeat_slots'][i] for i in (1, 2, 3)] == challenge['repeat_by_slot']
    assert len(primary['visits']) == coverage['distinct_coins'] == challenge['unique_selected'] == 8
    assert coverage['discovery']['priced'] == challenge['priced'] == 673
    assert coverage['discovery']['gap'] == challenge['absent_from_priced'] == 36
    assert sum(len(v) for v in primary['visits'].values()) == challenge['selected'] == 36
    assert challenge['eligible_alternatives'] is None
    assert coverage['screens'] == coverage['partial'] == 12 and not coverage['held'] + coverage['unknown']
    assert coverage['entry_refusals'] == dict(entry_route_refused=1, entry_wrong_pool=1,
                                                 entry_response=1, entry_impact=2)
    assert coverage['chart_ready'] == dict(repeat=13, assigned=1)
    return dict(screens=coverage['screens'], first_outcomes=primary['reasons'], discovery=coverage['discovery'],
                unselected=primary['unselected'], distinct_unselected=challenge['never_selected_distinct_bounds'],
                unseen_through=primary['unseen_through'], synthetic=primary['synthetic'])


if __name__ == '__main__':
    print(json.dumps(verify(), sort_keys=True))
