"""Offline proposal. Summarize only at the existing unsupported-split rejection.

The public reason and the rejection remain unchanged. No payload, value, identity
or address leaves the function. It makes no decision about route acceptability.
"""


def split_detail(step):
    """Name the first failed predicate only, preserving the reader's guard order."""
    if type(step) is not dict or "bps" not in step:
        return "outside_branch"
    basis = step["bps"]
    if type(basis) is not int:
        return "bps_null" if basis is None else "bps_type"
    if basis <= 0:
        return "bps_nonpositive"
    if basis > 10_000:
        return "bps_over_max"
    alternatives = step.get("candidateSwaps")
    if alternatives is None:
        return "outside_branch"
    if type(alternatives) is not list:
        return "candidates_type"
    return "candidates_present" if alternatives else "outside_branch"
