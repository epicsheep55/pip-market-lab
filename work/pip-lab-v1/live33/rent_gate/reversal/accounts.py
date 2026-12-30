"""Necessary account-creation conditions for a synthetic USDC purchase.

Returns (new target bytes, new owner WSOL bytes), or None to hold.
This is conditional on the independently validated mint, canonical route,
listing, controls, book readiness and simulation described in Source.md.
No balances, deposits, rates or permissions are inferred.
"""


def accounts(program: str, *, target: str, bridge: str, intermediate: bool,
             setup: tuple[str, ...], bridge_writable: bool,
             reverse_writable: bool = False) -> tuple[int, int] | None:
    """States are 'missing', 'empty' and 'funded' after independent checks.

    'intermediate' is the decoder's owner-controlled WSOL flag. 'setup'
    contains verified idempotent instructions named 'target' or 'bridge'.
    Use reverse_writable=True if the sale route writes the owner's WSOL.
    The default models a return with no such requirement.
    """
    if type(program) is not str or program not in ("spl", "token2022"):
        return None
    if any(type(flag) is not bool for flag in (intermediate, bridge_writable, reverse_writable)):
        return None
    # A positive or quarantined target is occupied even without a managed lot.
    if type(target) is not str or target not in ("missing", "empty"):
        return None
    if type(bridge) is not str or bridge not in ("missing", "empty", "funded"):
        return None
    if type(setup) is not tuple or len(setup) > 2 or any(
        type(item) is not str or item not in ("target", "bridge") for item in setup
    ):
        return None
    if len(set(setup)) != len(setup) or bridge_writable != intermediate:
        return None
    if "bridge" in setup and not intermediate:
        return None
    if target == "missing" and "target" not in setup:
        return None
    # A later sale cannot rely on a fresh creation of owner WSOL.
    if bridge == "missing" and (bridge_writable or reverse_writable) and "bridge" not in setup:
        return None
    target_size = 170 if program == "token2022" else 165
    return (target_size if target == "missing" else 0,
            165 if bridge == "missing" and bridge_writable else 0)


def tests() -> int:
    count = 0
    for program, size in (("spl", 165), ("token2022", 170)):
        for target, target_setup, new in (
            ("missing", ("target",), size),
            ("empty", (), 0),
            ("empty", ("target",), 0),
        ):
            for bridge, use, include, reverse, expected in (
                ("missing", False, False, False, 0),
                ("missing", False, False, True, None),
                ("missing", True, False, False, None),
                ("missing", True, True, True, 165),
                ("empty", True, False, True, 0),
                ("empty", True, True, True, 0),
                ("funded", True, False, True, 0),
                ("funded", True, True, True, 0),
                ("funded", False, False, False, 0),
            ):
                setup = (("bridge",) if include else ()) + target_setup
                got = accounts(program, target=target, bridge=bridge, intermediate=use,
                               setup=setup, bridge_writable=use, reverse_writable=reverse)
                assert got == (None if expected is None else (new, expected))
                count += 1
    base = dict(program="spl", target="missing", bridge="missing",
                intermediate=False, setup=("target",), bridge_writable=False)
    for change in (
        dict(program="unknown"), dict(target="funded"), dict(target="quarantined"),
        dict(target="disappeared"), dict(bridge="changed"), dict(bridge=None),
        dict(setup=()), dict(setup=("target", "target")), dict(setup=("target", "bridge")),
        dict(setup=("target", "other")), dict(setup=["target"]), dict(setup=([],)),
        dict(bridge_writable=True), dict(intermediate=True), dict(intermediate=0),
        dict(bridge_writable=0), dict(reverse_writable=1),
    ):
        assert accounts(**(base | change)) is None
        count += 1
    # A return can use pre-existing WSOL even when a forward SPL route
    # does not write owner WSOL. Both routes still need independent checks.
    assert accounts(**(base | dict(bridge="empty", reverse_writable=True))) == (165, 0)
    return count + 1
