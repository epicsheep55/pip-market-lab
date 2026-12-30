"""Check declared economic line IDs, including zero and embedded charges.

Distinct lines may share a document. This check cannot authenticate a line or
detect an economic item relabeled under a different valid ID.
"""
import re


_LINES = frozenset((
    "entry.network", "entry.priority", "entry.setup", "entry.other",
    "exit.network", "exit.priority", "exit.setup", "exit.other", "rent",
))


def validate(origins):
    """Require a separate, canonical ID for every charge and the rent deposit."""
    if (type(origins) is not dict or any(type(k) is not str for k in origins)
            or origins.keys() != _LINES):
        raise ValueError("expected all nine charge line keys exactly once")
    seen = set()
    for line in origins.values():
        if type(line) is not str or re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", line) is None:
            raise ValueError("invalid charge line ID")
        if line in seen:
            raise ValueError("repeated charge line ID")
        seen.add(line)
    return True


def check():
    """Count one valid example and each independently rejected malformed input."""
    good = {
        "entry.network": "a", "entry.priority": "doc1_zero", "entry.setup": "doc1-setup",
        "entry.other": "doc1_other", "exit.network": "doc2-network",
        "exit.priority": "doc2_embedded", "exit.setup": "doc2-setup",
        "exit.other": "doc2_other", "rent": "r" + "0" * 63,
    }
    if validate(good) is not True:
        raise AssertionError("valid charge lines rejected")
    count = 1

    def reject(label, candidate):
        nonlocal count
        try:
            validate(candidate)
        except ValueError:
            count += 1
            return
        raise AssertionError(label)

    for bad in (None, [], tuple(good.items()), "origins", {}):
        reject("malformed origin map", bad)
    reject("extra key", dict(good, extra="extra"))
    reject("renamed key", {("Rent" if k == "rent" else k): v for k, v in good.items()})
    keys = tuple(good)
    for i, key in enumerate(keys):
        missing = good.copy()
        del missing[key]
        reject("missing " + key, missing)
        for other in keys[i + 1:]:
            reject("shared ID across " + key + " and " + other, {**good, other: good[key]})
    for bad in (None, False, 0, [], {}, b"a", "", "a" * 65,
                "0first", "_first", "-first", "A", "Doc1_zero", "a ", " a",
                "a\t", "a\n", "a b", "a.b", "a/b", "a\x00", "\u00e9", "a\uff11"):
        reject("malformed or aliased ID", dict(good, rent=bad))
    return count
