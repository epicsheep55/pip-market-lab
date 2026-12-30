"""Weight only the supplied timing differences. Python 3.12 -B."""
from collections import Counter, defaultdict
import csv
from fractions import Fraction as F
from hashlib import sha256
from io import StringIO
from itertools import product
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / "timing" / "Differences.csv"
PERIODS = ("early", "later", "recent")
CHARGES = ("0", "200")
PARTS = ("all", "ZEC", "excluding_ZEC")


def read():
    assert sha256((HERE / "Scope.md").read_bytes()).hexdigest() == (
        "24630dc7d02aa1013aca57d192fb31c0ba40c5fb1fff5180aa8a13088810ed62")
    assert sha256(SOURCE.read_bytes()).hexdigest() == (
        "194b877d29522a35106ba9994303b26648dcf6c410c4a4bccf5575c6a5647456")
    samples = defaultdict(list)
    absent, seen = Counter(), set()
    with SOURCE.open(encoding="ascii", newline="") as file:
        for row in csv.DictReader(file):
            period, micro, stamp = row["period"], row["micro"], row["decision"]
            assert period in PERIODS and micro in CHARGES
            assert (period, micro, stamp) not in seen
            seen.add((period, micro, stamp))
            symbol, month, hour = row["symbol"], stamp[:7], stamp[11:13]
            assert symbol and stamp.endswith(":00Z") and hour in ("00", "06", "12", "18")
            assert month == row["month"] and hour == row["hour"]
            count = int(row["peers"])
            assert count >= 0 and (count > 0) == bool(row["difference"])
            for part in ("all", "ZEC" if symbol == "ZEC" else "excluding_ZEC"):
                key = period, micro, part
                if count:
                    samples[key].append(((symbol, month, hour), F(row["difference"])))
                else:
                    absent[key] += 1
    print(len(seen), "input records")
    return samples, absent


def grouped(rows, key):
    sums, sizes = Counter(), Counter()
    for group, value in rows:
        sums[key(group)] += value
        sizes[key(group)] += 1
    means = {k: sums[k] / sizes[k] for k in sizes}
    equal = sum(means.values()) / len(means)
    # Check independently with inverse group sizes applied to individual observations.
    assert equal == sum(v / sizes[key(g)] for g, v in rows) / len(sizes)
    assert sum(F(1, sizes[key(g)] * len(sizes)) for g, _ in rows) == 1
    return equal, means, sizes


def fmt(x):
    return f"{x:.15f}"


def outcome(base, other):
    if base == 0 or other == 0:
        return "zero"
    return "reversed" if base * other < 0 else "same"


def calculate():
    samples, absent = read()
    summary, months = [], []
    for key in product(PERIODS, CHARGES, PARTS):
        rows = samples[key]
        row = dict(period=key[0], micro=key[1], partition=key[2],
                   matched=len(rows), absent=absent[key])
        summary.append(row)
        if not rows:
            row.update(group_sign="unavailable", month_sign="unavailable")
            continue
        base = sum(v for g, v in rows) / len(rows)
        group, _, sizes = grouped(rows, lambda g: g)
        monthly, by_month, per_month = grouped(rows, lambda g: g[1])
        row.update(groups=len(sizes), repeated_groups=sum(n > 1 for n in sizes.values()),
                   max_repetitions=max(sizes.values()), months=len(by_month),
                   positive_months=sum(x > 0 for x in by_month.values()),
                   zero_months=sum(x == 0 for x in by_month.values()),
                   per_pick_usd=fmt(base), equal_group_usd=fmt(group), equal_month_usd=fmt(monthly),
                   group_sign=outcome(base, group), month_sign=outcome(base, monthly))
        for m, value in sorted(by_month.items()):
            months.append(dict(period=key[0], micro=key[1], partition=key[2], month=m,
                               selections=per_month[m], mean_usd=fmt(value),
                               sign=(value > 0) - (value < 0)))
    assert len(summary) == 18
    for period, micro in product(PERIODS, CHARGES):
        whole, zec, others = [samples[period, micro, part] for part in PARTS]
        assert Counter(whole) == Counter(zec) + Counter(others)
    return summary, months


def publish(name, rows):
    text = StringIO(newline="")
    fields = list(dict.fromkeys(field for row in rows for field in row))
    writer = csv.DictWriter(text, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    expected = text.getvalue().encode("ascii")
    if sys.argv[1] == "record":
        with (HERE / name).open("xb") as handle:
            handle.write(expected)
    assert (HERE / name).read_bytes() == expected
    print(name, len(rows), "rows verified")


if __name__ == "__main__":
    assert sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and __debug__
    assert sys.argv[1:] in (["record"], ["verify"])
    summary, months = calculate()
    publish("Sensitivity.csv", summary)
    publish("Months.csv", months)
