"""Classify absent legs without copying untrusted text into results."""
SIDES = ("buy", "sale")
TAGS = frozenset((
    "safety no_sale availability chart deferred impact timeout expired cooldown throttled "
    "no_quote http extra_asset bridge split wrong_pool unsupported threshold unverified "
    "malformed invalid inconsistent missing unavailable verified other "
    "no_observation prior_leg_missing"
).split())
MISSING = {side: {tag: side + "_missing_" + tag for tag in TAGS} for side in SIDES}


def check(x):
    errors = []
    if type(x) is not dict:
        x = {}
    screen = x.get("screen")
    if type(screen) is not dict:
        screen = {}
    reasons = x.get("missing")
    if type(reasons) is not dict:
        reasons = {}
    if reasons.keys() != set(SIDES):
        errors.append("missing_schema")
    for side in SIDES:
        leg = screen.get(side)
        reason = reasons.get(side)
        valid = type(reason) is str and reason in TAGS
        if type(leg) is not dict:
            if side not in screen or leg is not None:
                errors.append(side + "_leg_invalid")
            errors.append(MISSING[side][reason] if valid else side + "_missing_unspecified")
        elif reason is not None:
            errors.append(side + "_reason_conflict")
        if reason is not None and not valid:
            errors.append(side + "_reason_invalid")
    return tuple(errors)
