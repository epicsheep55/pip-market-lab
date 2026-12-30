"""Anonymous arithmetic only. Enumerate row assignments, not an archive."""

from itertools import product


def _possibilities():
    # Each matched row can have a measured half, a measured .82 or neither.
    # Zero through six cost marks exercise multiplicity beyond every row count.
    table = {}
    for n in range(4):
        for kinds in product(("half", "other", "neither"), repeat=n):
            for marks in product(range(7), repeat=n):
                if sum(marks) > 6:
                    continue
                signature = n, kinds.count("half"), kinds.count("other"), sum(marks)
                raw, unique = table.setdefault(signature, (set(), set()))
                unmarked = sum(k == "half" and count == 0
                               for k, count in zip(kinds, marks, strict=True))
                raw.add(unmarked)
                if all(count <= 1 for count in marks):
                    unique.add(unmarked)
    return table


def tests(fn) -> int:
    calls = 0

    def check(signature, expected):
        nonlocal calls
        calls += 1
        got = fn(*signature)
        if type(got) is not dict or got.keys() != expected.keys():
            raise AssertionError((signature, "fields"))
        for name, bounds in expected.items():
            value = got[name]
            if value is not None and (type(value) is not tuple or any(type(i) is not int for i in value)):
                raise AssertionError((signature, name, "type"))
            if value != bounds:
                raise AssertionError((signature, name, bounds, value))

    for signature, possibilities in _possibilities().items():
        expected = {}
        for key, counts in zip(("raw", "unique"), possibilities, strict=True):
            expected[key] = (min(counts), max(counts)) if counts else None
        check(signature, expected)
    # Large duplicate count: every mark could land on the same non-half.
    check((3, 2, 1, 37), dict(raw=(0, 2), unique=None))
    check((3, 3, 0, 37), dict(raw=(0, 2), unique=None))

    invalid = [(-1, 0, 0, 0), (4, 1, 1, 0), (0, 0, 0, 1), (0, 1, 0, 0),
               (2, -1, 1, 1), (2, 1, -1, 1), (2, 2, 1, 1), (2, 0, 3, 1),
               (1, 2, 0, 1), (2, 1, 1, -1)]
    for position in range(4):
        for bad in (True, False, 1.0, "1", None):
            entry = [1, 0, 0, 0]
            entry[position] = bad
            invalid.append(tuple(entry))
    for signature in invalid:
        try:
            fn(*signature)
        except ValueError:
            calls += 1
        else:
            raise AssertionError(("accepted invalid signature", signature))
    return calls
