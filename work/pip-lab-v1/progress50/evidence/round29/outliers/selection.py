"""Select a single example from already evaluated synthetic observations."""


def select(scans, at_review):
    """Keep the first scan match even if it has since expired."""
    if type(scans) is not list or type(at_review) is not list or len(scans) != len(at_review):
        raise ValueError("Expected two equal-length lists")
    if any(type(flag) is not bool for group in (scans, at_review) for flag in group):
        raise ValueError("Each scan and review result must be a boolean")

    matching = [i for i, eligible in enumerate(scans) if eligible]
    first = matching[0] if matching else None
    expired = first is not None and not at_review[first]
    return dict(first=first, accepted_index=None if expired else first,
                matching=matching, rejected=len(scans)-len(matching), expired=expired)
