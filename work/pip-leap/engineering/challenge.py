"""Independent diff replay and an exhaustive small synthetic quote alphabet."""
from itertools import product
import re
from checks import INPUTS, HERE, SOURCE, T, fixture, pure, read, tick, propose


def replay(raw):
    """Apply the packaged unified hunks to strings only, checking every context line."""
    lines = (HERE / "candidate.diff").read_text(encoding="utf-8").splitlines(True)
    result = raw.copy()
    cursor = hunks = 0
    while cursor < len(lines):
        old = lines[cursor].strip()
        new = lines[cursor+1].strip()
        assert old.startswith("--- a/") and new.startswith("+++ b/") and old[6:] == new[6:]
        name = old[6:]
        assert name in INPUTS
        cursor += 2
        src = raw[name].splitlines(True)
        dst = []
        pos = 0
        while cursor < len(lines) and lines[cursor].startswith("@@"):
            header = re.match(r"@@ -(\d+),(\d+) \+(\d+),(\d+) @@", lines[cursor])
            start, n, dest, m = map(int, header.groups())
            assert pos <= start-1
            dst.extend(src[pos:start-1])
            pos = start-1
            assert len(dst) == dest-1
            cursor += 1
            hunks += 1
            while cursor < len(lines) and not lines[cursor].startswith(("@@", "--- a/")):
                tag, content = lines[cursor][0], lines[cursor][1:]
                assert tag in " +-"
                if tag != "+":
                    assert src[pos] == content
                    pos += 1
                if tag != "-":
                    dst.append(content)
                cursor += 1
            assert pos == start-1+n and len(dst) == dest-1+m
        result[name] = "".join(dst+src[pos:])
    assert result == propose(raw)
    return result, hunks


def candidate_sequences(lib):
    # Each token has a different known meaning. Invalid, stale and future rows are inert.
    alphabet = [
        (tick(stamp=T-1, bidPrice="98"), (T-1, 98)),
        (tick(bidPrice="99"), (T, 99)),
        (tick(bidPrice="100"), (T, 100)),
        (tick(stamp=T+1, bidPrice="101", askPrice="102"), (T+1, 101)),
        (tick(stamp=T+1, askQty=0), None),
        (tick(stamp=T-120), None),
        (tick(stamp=T+2), None),
    ]
    total = conflicted = retry_checks = 0
    for size in range(1, 5):
        for choices in product(alphabet, repeat=size):
            vals = [v for _, v in choices if v]
            newest = max((t for t, _ in vals), default=None)
            winners = {v for v in vals if v[0] == newest}
            expected = winners if len(winners) == 1 else set()
            rows = [r for r, _ in choices] + [tick("XYZUSDT", stamp=T+1)]
            reader = fixture()
            actual = {(s.at, s.bid) for s in read(lib, rows, T+1, reader) if s.base == "BTC"}
            assert actual == expected
            total += 1
            if len(winners) > 1:
                conflicted += 1
                for age in (65, 120):
                    for i in (0, 1, 2, 3):
                        again = [alphabet[i][0], tick("XYZUSDT", stamp=T+age)]
                        got = read(lib, again, T+age, reader)
                        assert any(s.base == "BTC" for s in got) == (i == 3)
                        retry_checks += 1
    return total, conflicted, retry_checks


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    raw = {name: (SOURCE / name).read_text(encoding="utf-8-sig") for name in INPUTS}
    rebuilt, count = replay(raw)
    total, conflicts, retries = candidate_sequences(pure(rebuilt))
    print(f"{count} hunks rebuilt in memory. {total} sequences, {conflicts} conflicts, {retries} follow-up checks passed.")
