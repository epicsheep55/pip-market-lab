"""PIP-444. Check a day-level metadata export against a separately retained pin.

This comparison cannot authenticate a pin or establish whether days were unseen.
The caller must preserve the original snapshot separately from subsequent exports.
"""

import json
import re


def _snapshot(rows):
    if type(rows) is not list or not rows:
        raise ValueError("expected a nonempty snapshot list")
    index = {}
    for row in rows:
        if type(row) is not tuple or len(row) != 5:
            raise ValueError("expected a five-field tuple")
        feed, asset, opened, revision, digest = row
        for label in (feed, asset):
            if type(label) is not str or not label or label.strip() != label:
                raise ValueError("invalid feed or asset")
        if type(opened) is not int or opened % 86400:
            raise ValueError("expected integer UTC midnight seconds")
        if type(revision) is not int or revision != 1:
            raise ValueError("expected initial revision")
        if type(digest) is not str or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError("invalid digest")
        key = (feed, asset, opened)
        if key in index:
            raise ValueError("duplicate feed, asset and day")
        index[key] = (revision, digest)
    return index


def guard(pinned, current):
    """Validate both snapshots, then require exact membership and metadata."""
    original = _snapshot(pinned)
    observed = _snapshot(current)
    if original.keys() != observed.keys():
        raise ValueError("snapshot membership changed")
    if original != observed:
        raise ValueError("pinned metadata changed")
    return True


def check():
    day = 86400
    first = ("source-a", "item-a", day, 1, "ab" * 32)
    other = ("source-b", "item-a", day, 1, "cd" * 32)
    next_day = ("source-a", "item-a", 2 * day, 1, "0" * 64)
    other_asset = ("source-a", "item-b", day, 1, "1" * 64)
    pinned = [first, other, next_day, other_asset]
    for observed in (pinned.copy(), pinned[::-1]):
        before = observed.copy()
        if guard(pinned, observed) is not True or observed != before:
            raise AssertionError("unchanged snapshot failed or was mutated")

    def reject(name, left, right):
        try:
            guard(left, right)
        except ValueError:
            return
        raise AssertionError(f"accepted {name}")

    changed = first[:-1] + ("ab" * 31 + "ac",)
    variants = {
        "deleted": pinned[1:],
        "added": pinned + [("source-c", *first[1:])],
        "rekeyed": [("source-c", *first[1:]), *pinned[1:]],
        "digest changed": [changed, *pinned[1:]],
        "identical duplicate": pinned + [first],
        "changed duplicate": [changed, *pinned],
        "revision changed": [(*first[:3], 2, first[4]), *pinned[1:]],
    }
    for name, variant in variants.items():
        reject(name, pinned, variant)
        reject(name, variant, pinned)

    malformed = [
        None, [], (first,), [None], [list(first)], [first[:-1]], [(*first, 0)],
        [first, first], [first, changed],
    ]
    for field, values in enumerate((
        ("", "  ", " source", None, 1),
        ("", "\t", "asset ", False, []),
        (False, day + 1, float(day), str(day), None),
        (True, 0, 2, 1.0, "1", None),
        ("a" * 63, "a" * 65, "A" * 64, "g" * 64, "a" * 64 + "\n", b"a" * 64, None),
    )):
        for value in values:
            malformed.append([(*first[:field], value, *first[field + 1:])])
    for candidate in malformed:
        # Matching malformed rows must fail even when ordinary equality succeeds.
        reject("matching invalid snapshots", candidate, candidate)
    if pinned != [first, other, next_day, other_asset]:
        raise AssertionError("pin mutated")
    return {
        "synthetic": True,
        "accepted": 2,
        "rejected": 2 * len(variants) + len(malformed),
        "mutations_checked_in_both_directions": list(variants),
        "matching_invalid_snapshots_rejected": len(malformed),
    }


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
