"""PIP-438. Incremental setup in lamports for one new destination.

The caller supplies an authenticated size-to-lamports map from
progress50/steps/size/Rents.json and a verified bridge state. 'absent' means
the route needs no bridge. 'present' certifies reuse, not mere existence.
Only 'new' requires a second deposit. No existing backing becomes spendable.
"""


def reserve(size: int, bridge: str, rents: dict) -> int:
    """Refuse unknown setup or incomplete, ambiguous deposit minima."""
    if type(size) is not int or size not in (165, 170):
        raise ValueError("unknown destination size")
    if type(bridge) is not str or bridge not in ("absent", "present", "new"):
        raise ValueError("bridge requirement or reuse not verified")
    if (type(rents) is not dict or rents.keys() != {165, 170}
            or any(type(k) is not int or type(v) is not int or v <= 0
                   for k, v in rents.items())):
        raise ValueError("verified whole-lamport minima for both sizes required")
    return rents[size] + (rents[165] if bridge == "new" else 0)


def tests() -> int:
    """Synthetic controls, independent of all archived values."""
    count = 0
    example = {165: 101, 170: 113}
    for size, state, expected in (
        (165, "absent", 101), (165, "present", 101), (165, "new", 202),
        (170, "absent", 113), (170, "present", 113), (170, "new", 214),
    ):
        actual = reserve(size, state, example)
        if type(actual) is not int or actual != expected or example != {165: 101, 170: 113}:
            raise AssertionError((size, state, expected, actual))
        count += 1

    def reject(size, state, amounts):
        nonlocal count
        try:
            reserve(size, state, amounts)
        except ValueError:
            count += 1
            return
        raise AssertionError("unsupported setup treated as known")

    for bad in (None, True, 164, 166, 171, "170", 165.0):
        reject(bad, "absent", example)
    for bad in (None, False, "", "unknown", "existing", "unverified", "missing",
                "present ", "Present", "failed", "pending", "quarantined", []):
        reject(170, bad, example)
    for bad in (None, [], {}, {165: 100}, {170: 110}, {"165": 100, "170": 110},
                {165.0: 100, 170: 110}, {165: 100, 170: 110, 180: 130}):
        reject(170, "new", bad)
    for bad in (None, False, True, 0, -1, "101", 101.0):
        reject(170, "new", {165: bad, 170: 110})
        reject(170, "present", {165: 100, 170: bad})
    return count
