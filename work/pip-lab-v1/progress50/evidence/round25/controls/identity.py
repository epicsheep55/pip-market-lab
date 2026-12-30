"""Check one normalized observation stream against all earlier paper tests."""
from itertools import chain


def validate(rows, prior):
    """Reject reused attempts or evidence, including copies presented under new labels.

    IDs are opaque. Times already have canonical UTC spelling. Evidence digests
    share one namespace across roles. No credit or exception for a demonstration.
    """
    seen = {key: set() for key in ("id", "signal", "entry", "exit")}
    references = set()
    for row in chain(prior, rows):
        for key, used in seen.items():
            value = row.get(key)
            if value is None and key in ("entry", "exit"):
                continue
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"missing or invalid {key}")
            if value in used:
                raise ValueError(f"duplicate {key}")
            used.add(value)
        for key in ("signal_ref", "entry_ref", "exit_ref", "costs_ref", "review_ref"):
            value = row.get(key)
            if value is None:
                continue
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"invalid {key}")
            digest = value.lower()
            if digest in references:
                raise ValueError(f"duplicate evidence at {key}")
            references.add(digest)
