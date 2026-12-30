"""Run the three pinned scheduling experiments offline with Python 3.12 -B -I -S."""
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent


def verify():
    if not __debug__:
        raise RuntimeError('Assertions must be enabled')
    owners = json.loads((HERE / 'Owners.json').read_bytes())
    assert [(o['id'], o['file']) for o in owners] == [
        ('opportunity', 'lead/schedule.py'), ('months', 'months/verify.py'), ('critic', 'critic/check.py')]
    lead, memory, critique = (runpy.run_path(str(HERE / o['file']))['verify']() for o in owners)
    assert memory['first'] == 'ownership or lock' and memory['penalty'] == [2, 2, 2, 0, 0]
    assert critique['hard_seconds'] == memory['seconds'][2] == 300
    assert memory['short_pool_selected'] and lead['three'] == lead['memory_free']
    assert memory['reserved_selected'] and lead['protected_recheck_bad'] == [1, 2]
    assert lead['resumed_rejection_13'] == [1, 2, 13] and memory['later_review_renewed']
    assert memory['all_delayed_retained'] == critique['all_delayed_survivors'] == 1
    assert critique['rotations'] == 46
    return dict(schedule=lead, memory=memory, independent=critique)


if __name__ == '__main__':
    print(json.dumps(verify(), sort_keys=True))
