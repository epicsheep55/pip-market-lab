"""PIP-419. Only nomination status and overlap logic, without price inputs."""
from itertools import product


def retained(candidate, base, extra):
    if not candidate:
        assert base == extra == "blank"
        return ""
    assert base in STATES and extra in STATES
    return candidate if base == extra == "pass" else ""


STATES = ("buy", "sell", "nonpositive", "pass")


def check(overlap):
    assert retained("", "blank", "blank") == ""
    pairs = list(product(STATES, repeat=2))
    out = [retained("SOL", a, b) for a, b in pairs]
    assert out == [""] * 15 + ["SOL"]
    parent = {(i, "SOL") for i in range(20)}
    for n in range(21):
        subset = {(i, "SOL") for i in range(n)}
        r = overlap(subset, parent)
        assert r == dict(shared=n, union=20, near=n >= 19, exact=n == 20)
    # Equal date and different coin contributes two distinct pairs.
    swapped = {(0, "ETH")} | {(i, "SOL") for i in range(1, 20)}
    assert overlap(swapped, parent) == dict(shared=19, union=21, near=False, exact=False)
    return {"guard_cases": len(pairs)+1, "subset_cases": 21, "swapped_coin_cases": 1}
