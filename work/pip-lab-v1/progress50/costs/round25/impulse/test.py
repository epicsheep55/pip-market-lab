"""Run with Python 3.12 -B -I -S. Only synthetic integer amounts are used."""
from pathlib import Path
from runpy import run_path

entry_decision = run_path(str(Path(__file__).with_name("entry.py")))["entry_decision"]


class IntSubclass(int):
    pass


def check():
    known = (
        ((499_999, 0, 0, 500_000), "principal"),
        ((500_000, 0, 0, 500_000), "accepted"),
        ((500_001, 0, 0, 500_001), "principal"),
        ((0, 0, 0, 0), "principal"),
        ((500_000, 0, 0, 0), "funds"),
        ((500_000, 0, 0, 499_999), "funds"),
        ((500_000, 0, 0, 500_001), "accepted"),
        ((500_000, 19_999, 100_000, 620_000), "accepted"),
        ((500_000, 20_000, 100_000, 620_000), "accepted"),
        ((500_000, 20_001, 100_000, 620_001), "cap"),
        ((500_000, 20_000, 100_001, 620_001), "cap"),
        ((500_000, 20_000, 100_000, 619_999), "funds"),
        ((500_000, 20_000, 100_000, 620_001), "accepted"),
        ((500_000, 0, 120_000, 620_000), "accepted"),
        ((500_000, 120_000, 0, 620_000), "accepted"),
        ((500_000, 0, 120_001, 0), "cap"),
        ((500_001, 120_000, 0, 0), "principal"),
        ((500_000, 1, 1, 500_001), "funds"),
    )
    for args, expected in known:
        assert entry_decision(*args) == expected, args

    valid = (500_000, 20_000, 100_000, 620_000)
    missing = 0
    for mask in range(1, 16):
        args = [None if mask & (1 << i) else n for i, n in enumerate(valid)]
        assert entry_decision(*args) == "unknown", args
        missing += 1

    invalid = 0
    for i in range(4):
        for bad in (True, False, -1, float(valid[i]), 0.5, str(valid[i]), [], IntSubclass(valid[i])):
            for with_missing in (False, True):
                args = list(valid)
                args[i] = bad
                if with_missing:
                    args[(i + 1) % 4] = None
                try:
                    entry_decision(*args)
                except ValueError:
                    invalid += 1
                else:
                    raise AssertionError(args)
    assert (len(known), missing, invalid) == (18, 15, 64)
    print(f"{len(known) + missing + invalid} passed ({len(known)} known, {missing} missing, {invalid} invalid)")


if __name__ == "__main__":
    check()
