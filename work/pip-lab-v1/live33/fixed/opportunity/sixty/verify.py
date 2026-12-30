"""Python 3.12 -B -I -S. Plan and historical evidence only. No new observations."""
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent


def verify():
    if not __debug__:
        raise RuntimeError('Assertions are required')
    owners = json.loads((HERE / 'Owners.json').read_bytes())
    assert [(o['id'], o['file']) for o in owners] == [
        ('opportunity', 'lead/bounds.py'), ('months', 'months/verify.py'), ('critic', 'critic/check.py')]
    primary, independent, challenge = [runpy.run_path(str(HERE / o['file']))['verify']() for o in owners]
    mix, total = primary['prior_mix'], independent['prior_counts']
    ctrl = challenge['prior']
    assert mix['repeat'] == total['repeats'] == ctrl['repeats']
    assert mix['measured'] + mix['ambiguous'] == total['safety_holds'] == ctrl['safety_refused']
    assert mix['observed_40'] == ctrl['macro_observed_40'] and mix['observed_60'] == ctrl['macro_observed_60']
    assert ctrl['macro_absent_40'] == total['selected'] - mix['observed_40'] - mix['observed_60']
    assert primary['outside'] == total['retained_outside_slots']
    assert primary['prospective_capacity'] == independent['plan_assignment_capacity'] == [0,challenge['plan']['assigned_max']]
    assert independent['plan_availability'] is primary['prospective_result'] is None
    return dict(historical=primary['prior_mix'], unselected_distinct=primary['distinct_outside'],
                missing_rank_bounds=independent['prior_direct_displacement_bounds'],
                possible_repeat_origins=ctrl['after_assigned_60'],
                planned_positions=challenge['plan']['positions'], capacity=primary['prospective_capacity'],
                new_data_used=False)


if __name__ == '__main__':
    print(json.dumps(verify(), sort_keys=True))
