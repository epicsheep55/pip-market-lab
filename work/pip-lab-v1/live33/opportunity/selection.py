"""Reconcile passive counts at the rotation and final shortlist boundaries.

No identities are needed. An observed return from outside the rotated set
cannot be assumed to be a repeat. Keep any ambiguous omission unattributed.
"""
from pathlib import Path
import runpy


def selection(pool, after_rotation, dropped_repeats, final, swaps=0, outside_returns=0):
    """One batch. dropped_repeats is _rotate's return before swaps are counted."""
    values = (pool, after_rotation, dropped_repeats, final, swaps, outside_returns)
    if not all(type(x) is int and x >= 0 for x in values):
        raise ValueError('Counts must be non-negative integers')
    omitted = pool - after_rotation
    if not (0 <= final <= min(6,after_rotation) and dropped_repeats <= omitted
            and outside_returns <= min(omitted, swaps)
            and swaps <= min(1,final) and swaps-outside_returns <= after_rotation-final):
        raise ValueError('Inconsistent selection counts')
    lower = max(0, dropped_repeats - outside_returns)
    upper = min(dropped_repeats, omitted - outside_returns)
    return dict(repeat_deferred=lower, outside_final_shortlist=pool-final-upper,
                unattributed=upper-lower, inspected=final)


def check():
    # Enumerate anonymous combinations with a possible post-rotation swap.
    # The return-from-outside case is an accounting stress, not a claim
    # about which market would have been chosen in a real cycle.
    from itertools import combinations
    audited = 0
    for pool in range(1,9):
        for after in range(1,pool+1):
            omitted = pool-after
            for final in range(1,min(after,6)+1):
                for dropped in range(omitted+1):
                    for swaps,returned in ((0,0),(1,0),(1,1)):
                        if returned>omitted or swaps-returned>after-final:
                            continue
                        repeats = set(range(dropped))
                        outcomes = [len(repeats - set(admitted)) for admitted in
                                    combinations(range(omitted),returned)]
                        r = selection(pool, after, dropped, final, swaps, returned)
                        assert r['repeat_deferred'] == min(outcomes)
                        assert r['repeat_deferred'] + r['unattributed'] == max(outcomes)
                        assert sum(r.values()) == pool and r['inspected'] == final
                        audited += 1
    for bad in ((5,3,3,3),(5,3,1,4),(5,3,1,3,1,0),(8,8,0,8),(5,3,1,2,2,0),
                (5,3,1,2,0,1),(5,3,-1,3),(5,3,True,3)):
        try:
            selection(*bad)
        except ValueError:
            continue
        raise AssertionError('Impossible selection accepted')

    assert selection(5,3,1,3) == dict(repeat_deferred=1, outside_final_shortlist=1,
                                      unattributed=0, inspected=3)
    assert selection(5,3,1,3,1,1)['unattributed'] == 1
    # Exactly one swap inside a four-candidate set changes membership
    # but cannot count as a second missing candidate.
    assert selection(4,4,0,3,1,0) == selection(4,4,0,3,0,0)
    assert selection(4,4,0,3,1,0)['repeat_deferred'] == 0
    fixture = runpy.run_path(str(Path(__file__).resolve().parent/'examples.py'))['fixture']
    for counts in (selection(5,3,1,3),selection(5,3,1,3,1,1),selection(4,4,0,3,1,0)):
        reasons = {k:v for k,v in counts.items() if k != 'inspected'}
        result = fixture(sum(counts.values()),'selection',selection=reasons)
        assert counts == result['stages']['selection'] and result['demand'] == 'unknown'
    return audited


if __name__ == '__main__':
    print(check(), 'selection count combinations checked')
