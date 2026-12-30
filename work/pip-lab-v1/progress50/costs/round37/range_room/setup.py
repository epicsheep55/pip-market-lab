"""Forward setup permission only. A pass leaves route validity unresolved.

References below use the archived entry_clock/boundary3/scratch/live text.
The compact record represents a candidate endpoint and, when setup is true,
one canonical idempotent bridge setup. It contains no venue proof, account
metadata list, lookup table contents or evidence of the actual setup form.
"""


def _permission(c, *, idempotent=True, extra_setup=False, pump=False,
                extra_bridge_reference=False):
    # routes.py 134-156, 382 and preflight.py 172-190. At most one setup
    # per allowed mint. The destination has its own slot. Neither unrelated
    # setup nor cleanup is permitted. Existing records can use idempotent setup.
    if c["duplicate"] or c["cleanup"] or extra_setup:
        return False
    if c["setup"] and not idempotent:
        return False

    # preflight.py 168-169. This projection has one candidate endpoint.
    if c["target_mint"] != "candidate":
        return False

    # routes.py 172-198, 201-207, 225-237, 306-316. Token-2022 candidate
    # legs require a supported nonshared venue. PumpSwap always requires
    # owner authority, including original SPL. Shared controls below refer
    # only to other compatible venues. No candidate venue is established.
    if c["shared"] and (c["target_2022"] or pump):
        return False

    # routes.py 201-245, 264-269, 289-303, 327. A shared intermediary
    # uses a different authority. Its presence does not make the owner's
    # bridge writable. Direct paths have no owner bridge role either.
    owner_bridge = c["intermediate"] and not c["shared"]
    if c["forward"] != owner_bridge or (c["setup"] and not c["forward"]):
        return False

    # preflight.py 174-180. Both account and mint references matter.
    # Extra references, including readonly ones, are absent in the compact
    # fixture. Owner omission alone cannot prove the full reference check.
    if c["target_quarantine"] or (c["quarantine"] and
                                  (c["forward"] or extra_bridge_reference)):
        return False

    # preflight.py 191-202, tokens.py 47-50. Every listed bridge must
    # match even if omitted from the swap. None means omitted metadata
    # in this study. A Token-2022 candidate never changes the bridge program.
    if c["listing"] is not None:
        if not c["canonical"] or c["program"] not in ("spl", None):
            return False
    return True


def accepts(c):
    # Missing raw records and actual rent are separate later checks
    # (preflight.py 285-301). Reverse-leg permissions are out of scope.
    return _permission(c)


def tests():
    """Independent synthetic permission cases; no route or account data."""
    base = dict(listing=0, program="spl", canonical=True, quarantine=False,
                forward=True, setup=False, intermediate=True, cleanup=False,
                duplicate=False, shared=False, target_2022=False,
                target_quarantine=False, target_mint="candidate")
    shared = dict(shared=True, forward=False)
    direct = dict(intermediate=False, forward=False)
    cases = (
        ("owner hop", {}, True),
        ("existing idempotent", dict(setup=True), True),
        ("missing with setup", dict(listing=None, setup=True), True),
        ("absence left to raw check", dict(listing=None), True),
        ("positive unchanged listing", dict(listing=17), True),
        ("omitted original metadata", dict(program=None), True),
        ("wrong bridge program", dict(program="other"), False),
        ("noncanonical listing", dict(canonical=False), False),
        ("direct omitted bridge", direct, True),
        ("direct unexpected owner write", dict(intermediate=False), False),
        ("direct bridge setup", dict(direct, setup=True), False),
        ("missing owner write", dict(forward=False), False),
        ("unwritable setup", dict(forward=False, setup=True), False),
        ("shared omission at compatible venue", shared, True),
        ("shared owner write", dict(shared=True), False),
        ("shared setup", dict(shared, setup=True), False),
        ("shared Token-2022", dict(shared, target_2022=True), False),
        ("nonshared Token-2022", dict(target_2022=True, setup=True), True),
        ("candidate program does not extend to bridge",
         dict(target_2022=True, program="other"), False),
        ("wrong listed program even on direct path", dict(direct, program="other"), False),
        ("quarantined owner bridge", dict(quarantine=True), False),
        ("unreferenced quarantine", dict(direct, quarantine=True), True),
        ("quarantined candidate", dict(direct, target_quarantine=True), False),
        ("candidate cannot be bridge", dict(target_mint="wsol"), False),
        ("duplicate setup", dict(duplicate=True, setup=True), False),
        ("cleanup", dict(cleanup=True), False),
    )
    for name, changes, expected in cases:
        if accepts(dict(base, **changes)) is not expected:
            raise AssertionError(name)
    # Counterexamples to assumptions not represented in the compact record.
    extended = (
        ("non-idempotent setup", dict(setup=True), dict(idempotent=False)),
        ("unrelated setup", {}, dict(extra_setup=True)),
        ("shared SPL PumpSwap", shared, dict(pump=True)),
        ("quarantined mint still referenced", dict(shared, quarantine=True),
         dict(extra_bridge_reference=True)),
    )
    for name, changes, flags in extended:
        if _permission(dict(base, **changes), **flags) is not False:
            raise AssertionError(name)
    return len(cases) + len(extended)
