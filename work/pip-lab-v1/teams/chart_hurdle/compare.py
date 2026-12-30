"""PIP-110 synthetic quote ceiling. No external input, state, prices or I/O."""

_BYTES = {"none": 0, "target": 298, "tracker": 516, "bridge": 591, "both": 809}
_FACTORS = {"marks": (1, 1), "bands": (10609, 10000), "drift": (10609, 9700)}

# Half-microdollars preserve the exact deposits. At $60/SOL one lamport
# costs 0.06 microdollars. Each byte costs 2,575 lamports, or 309 half units.
_FEE = 6_000
_CAP = 1_640_000


def classify(planned: int, setup: str, top: int, bottom: int, mode: str) -> str:
    """Test existence of a whole-microdollar purchase under a gross quote bound.

    planned is an integer number of microdollars. top/bottom is the chart
    exit/entry ratio. The names 'tracker' and 'bridge' each include the
    destination, and 'both' includes all three. 'above' is only a scalar test.
    """
    if (type(planned) is not int or not 420_000 <= planned <= 820_000
            or type(top) is not int or type(bottom) is not int or top <= 0 or bottom <= 0
            or type(setup) is not str or setup not in _BYTES
            or type(mode) is not str or mode not in _FACTORS):
        raise ValueError("Expected a valid proposal, setup, positive integer ratio and mode")

    deposit = 309 * _BYTES[setup]
    principal = min(planned, (_CAP - deposit - _FEE) // 2)
    p = 2 * principal
    if (principal < 420_000 or 97 * p <= 85 * (p + deposit + _FEE) + 100 * _FEE
            or 5 * p < 200 * _FEE):
        return "opening"

    # For integer P, floor(P*r*M)-P = floor(P*(r*M-1)). A positive
    # gain requires r*M > 1, in which case the expression cannot fall
    # as P rises. Both opening constraints also favor larger P.
    num, den = _FACTORS[mode]
    gross = (principal * top * num) // (bottom * den)
    return "above" if 2 * gross > p + deposit + 2 * _FEE else "short"
