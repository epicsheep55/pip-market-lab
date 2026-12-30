"""Synthetic first appearances. Tiers identify preliminary targets, never booked inputs."""


def _enroll(screens):
    """Each screen is None or (elapsed seconds, ordered fictional rows).

    Rows give an anonymous coin ordinal, original target and presented target.
    A null presentation records a skip. A different tier records substitution.
    """
    if type(screens) is not list or len(screens) != 12:
        raise ValueError("twelve positions including missing screens")
    groups = {40: [], 60: [], 80: []}
    seen = {}
    audit = []
    stop = None
    previous = -1
    for screen, record in enumerate(screens, 1):
        if record is None:
            stop = (screen, None, "missing")
            break
        seconds, rows = record
        if type(seconds) is not int or seconds <= previous:
            raise ValueError("unordered screen")
        if seconds >= 1800:
            stop = (screen, None, "cutoff")
            break
        previous = seconds
        for slot, (coin, original, presented) in enumerate(rows, 1):
            if coin is None:
                stop = (screen, slot, "unknown_identity")
                break
            if (type(coin) is not int or coin <= 0 or type(original) is not int
                    or original not in groups or (presented is not None and
                    (type(presented) is not int or presented not in groups))):
                raise ValueError("invalid synthetic tier record")
            key = (screen, slot)
            if coin in seen:
                audit.append((key, "repeat", seen[coin]))
                continue
            seen[coin] = key
            if len(groups[original]) == 3:
                audit.append((key, "tier_full", original))
                continue
            state = ("skipped" if presented is None else
                     "substituted" if presented != original else "original")
            groups[original].append((key, state))
            audit.append((key, state, original))
        if stop:
            break
    return groups, audit, stop


def proof():
    checks = 0

    def require(ok, label):
        nonlocal checks
        if not ok:
            raise ValueError(label)
        checks += 1

    screens = [(i * 120, []) for i in range(12)]
    screens[0][1].extend([(1, 40, None), (2, 60, 80), (3, 80, 80)])
    screens[1][1].extend([(1, 80, 80), (2, 40, 40), (3, 60, 60)])
    # Third screen deliberately empty. No later position moves forward.
    for i in (3, 4, 5):
        screens[i][1].extend((3*i+j, tier, tier) for j, tier in enumerate((40, 60, 80)))
    full, audit, stop = _enroll(screens)
    require(stop is None and [len(g) for g in full.values()] == [3, 3, 3], "nine places")
    for j, (tier, first) in enumerate(((40, "skipped"), (60, "substituted"), (80, "original")), 1):
        require(full[tier] == [((1, j), first), ((4, j), "original"), ((5, j), "original")],
                "replaced first appearance or reassigned a tier")
        require(((2, j), "repeat", (1, j)) in audit, "repeat lost prior link")
        require(((6, j), "tier_full", tier) in audit, "later replacement")
    missing = screens.copy()
    missing[3] = None
    prefix, _, stop = _enroll(missing)
    require(stop == (4, None, "missing") and prefix == {k: v[:1] for k, v in full.items()},
            "assignment after a missing screen")
    partial = screens.copy()
    partial[3] = (360, [(9, 40, 40), (None, 60, 60), (11, 80, 80)])
    prefix, _, stop = _enroll(partial)
    require(stop == (4, 2, "unknown_identity") and prefix ==
            {40: full[40][:2], 60: full[60][:1], 80: full[80][:1]}, "erased prior slot")
    for seconds, count in ((1799, 1), (1800, 0)):
        edge = [(i, []) for i in range(11)] + [(seconds, [(1, 40, 40)])]
        require(len(_enroll(edge)[0][40]) == count, "exclusive half-hour cutoff")
    try:
        _enroll(screens[1:])
    except ValueError:
        require(True, "shortened schedule refused")
    else:
        raise ValueError("compressed schedule")
    return {
        "checks": checks,
        "places_by_target_cents": {str(k): len(v) for k, v in full.items()},
        "dispositions": {s: sum(event[1] == s for event in audit)
                         for s in ("original", "skipped", "substituted", "repeat", "tier_full")},
        "decision": "One first appearance per coin across all tiers. A skip or substitution keeps its original place.",
        "disproof": "An empty third screen preserved enrollment. A missing fourth screen left three known places. Unknown identity in its second slot left four.",
        "limits": "Fictional positions only. No assignment establishes a priced amount, purchase, sale or permission.",
    }
