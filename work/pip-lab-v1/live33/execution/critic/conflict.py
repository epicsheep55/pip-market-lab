"""PIP-461. Expose contradictory impact fields at the complete-pair boundary."""
from collections import Counter
from copy import deepcopy


OK = ("verified",2,True)
MASKS = ((), (0,), (1,), (0,1))


def fields(mixed, bad_sides, mirror, direct=.25):
    changes = {}
    for side in (0,1):
        token = ("Identity" if side == 0 else "iDENTity") if side in mixed else "identity"
        edits = {"priceImpact":direct}
        if side in bad_sides:
            edits["priceImpactPct"] = mirror
        elif mirror is not None or bad_sides:
            edits["priceImpactPct"] = "-0.0025" if direct < 0 else "0.0025"
        changes[side] = {"headers":{"content-encoding":token}, "edit":edits}
    return changes


def prior_checks(case_run, body_run):
    """Count distinct packets, keeping v1 and v2 readings on the same packets."""
    groups = Counter()
    for mixed in MASKS:
        for bad_sides in MASKS[1:]:
            for mirror in ("0.02", "-0.0025", False):
                packet = fields(mixed,bad_sides,mirror)
                original = case_run(False,deepcopy(packet))
                if not mixed:
                    assert original == OK
                    group = "previously_visible_lowercase"
                else:
                    assert original[1:] == (min(mixed)+1,False)
                    group = "other_leg_only" if set(mixed).isdisjoint(bad_sides) else "same_leg_or_both"
                assert case_run(True,deepcopy(packet)) == OK
                assert body_run(True,deepcopy(packet)) == OK
                groups[group] += 1
    assert groups == {"previously_visible_lowercase":9, "other_leg_only":6, "same_leg_or_both":21}
    return dict(groups)


def edge_checks(constrained_run):
    """Separate sensitivity checks on the meaning of dual-field consistency."""
    held = ("shadow hold",2,False)
    checks = (
        (.25, "0.00250001", OK),
        (.25, "0.002500010000001", held),
        (.0000001, "-0.000000001", held),
        (1.0, "0.0100000000000000001", held),
        (1.0, "0.0100000000000000000", OK),
    )
    for direct, mirror, expected in checks:
        assert constrained_run(True,fields((0,1),(0,1),mirror,direct)) == expected
    return {"probes":len(checks), "same_sign_tolerance_visible":True,
            "opposite_sign_held":True, "over_cap_mirror_held":True}


def check(case_run, body_run, constrained_run):
    groups = prior_checks(case_run,body_run)
    held = matched = single_field = 0
    for mixed in MASKS:
        for bad_sides in MASKS[1:]:
            for mirror in ("0.02", "-0.0025", False):
                result = constrained_run(True,fields(mixed,bad_sides,mirror))
                assert result == ("shadow hold",2,False), ("ambiguous pair", mixed,bad_sides)
                held += 1
        for sign in (+1,-1):
            for mirror in (None,"0.0025"):
                packet = fields(mixed,(),mirror,.25*sign)
                for reader in (case_run,body_run,constrained_run):
                    assert reader(True,deepcopy(packet)) == OK
                if mirror is None:
                    single_field += 1
                else:
                    matched += 1
    assert (held,matched,single_field) == (36,8,8)
    return {"pairs":held+matched+single_field,"contradictions_by_coding":groups,
            "visible_in_case_only":held,"visible_after_body_age_check":held,
            "new_exposures_vs_lowercase":held-groups["previously_visible_lowercase"],
            "held_in_pair_shadow":held,"consistent_dual_fields":matched,"numeric_only":single_field,
            "limit":"Synthetic pair status only. Neither evidence of actual provider responses nor order authority.",
            "live_authority":False,"verified_trades":0}
