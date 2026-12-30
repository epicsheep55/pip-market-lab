"""Cross-check omission schedules with a second implementation and synthetic thresholds."""
import csv
import hashlib
import json
from decimal import Decimal as D
from statistics import fmean

from rerank import HERE, NAMES, c, choose, digest, sources


def fixtures():
    names = c.TICKERS[:6]
    def market(n):
        return {s: (1.,) * 167 + (2. if i < n else .5,) for i, s in enumerate(names)}
    assert choose(market(4)) == names[0]  # Top return ties go alphabetically.
    assert choose(market(3)) is None
    assert choose(market(2)) == names[2]  # Equal negative z scores.
    assert choose({s: (1.,) * 168 for s in names}) is None
    no_short = market(4)
    for s in names[:4]:
        no_short[s] = (1.,) * 161 + (2.,) * 7
    assert choose(no_short) is None
    return 5


def reference(streams, i):
    # Re-express the thresholds as fractions and recompute both filters from closes.
    ratio = {s: a[i-1] / a[i-25] for s, a in streams.items()}
    market = sum(n > 1 for n in ratio.values()) / len(ratio)
    pick = ""
    if market >= .6:
        options = [(-ratio[s], s) for s, a in streams.items() if ratio[s] > 1 and a[i-1] / a[i-7] > 1]
        if options:
            pick = min(options)[1]
    if market <= .4:
        best_z = -1.75
        for s, a in streams.items():
            x = a[i-24:i]
            mu = fmean(x)
            width = fmean((v-mu)*(v-mu) for v in x) ** .5
            z = (x[-1] - mu) / width if width else 0
            dx = [x[j+1] - x[j] for j in range(9, 23)]
            gains = sum(max(v, 0) for v in dx)
            total = sum(map(abs, dx))
            if z < best_z and total > 0 and gains / total < .4:
                best_z, pick = z, s
    if not pick:
        return ("", "", "")
    a = streams[pick]
    remove = all(a[i-1] / a[i-168] > a[j] / a[j-1] for j in range(i-167, i))
    impulse = a[i-1] * 200 > a[i-7] * 201
    return pick, pick if remove else "", pick if impulse else ""


def read(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def main():
    if not __debug__:
        raise RuntimeError("assertions required")
    tests = fixtures()
    rows = read(HERE / "Accounts.csv")
    receipt = json.loads((HERE / "Checks.json").read_bytes())
    assert receipt["account_sha256"] == digest(HERE / "Accounts.csv")
    table = {(r["period"], r["omitted"], r["rule"], int(r["micro"])): r for r in rows}
    assert len(rows) == len(table) == 84
    controls = {("full", int(r["micro"])): D(r["passive"]) for r in read(HERE.parent / "Original.csv")
                if r["span"] == "all"}
    controls.update({("early", int(r["micro"])): D(r["passive"])
                     for r in read(HERE.parent / "transfer/Accounts.csv")
                     if r["period"] == "early" and r["rule"] == "original"})
    _, tapes, _ = c.inputs()
    matched = 0
    for period, data, end in (("full", tapes, c.END), ("early", sources.archive(), sources.SPLIT)):
        for omitted in c.TICKERS:
            streams = {s: tuple(float(data[s][i].close) for i in range(end))
                       for s in c.TICKERS if s != omitted}
            ref = [reference(streams, i) for i in range(168, end, 6)]
            for name, series in zip(NAMES, zip(*ref), strict=True):
                sig = hashlib.sha256(",".join(series).encode()).hexdigest()
                assert omitted not in series
                for charge in (0, 200):
                    row = table[period, omitted, name, charge]
                    assert row["nominations_sha256"] == sig
                    assert int(row["nominations"]) == sum(bool(v) for v in series)
                    assert D(row["passive"]) == controls[period, charge]
                    assert int(row[omitted + "_sales"]) == 0
                    assert int(row["sales"]) == sum(int(row[s + "_sales"]) for s in streams)
                    gains = [D(row[s + "_net"]) for s in streams]
                    assert D(row["cash"]) == 8 + sum(gains)
                    assert D(row["no_asset"]) == 8 + sum(gains) - max([D(0)] + gains)
                    assert D(row["no_best"]) == D(row["cash"]) - D(row["best_sale"])
                matched += len(series)
    result = dict(boundary_tests=tests, schedule_decisions_matched=matched, accounts_reconciled=len(rows),
                  passive_controls_checked=len(rows), checks_sha256=digest(HERE / "checks.py"))
    for hurdle in ("cash", "both", "both_and_100_sales", "both_and_100_and_omissions"):
        kept = []
        for name in NAMES:
            for omitted in c.TICKERS:
                sub = [row for row in rows if row["rule"] == name and row["omitted"] == omitted]
                if all(D(row["cash"]) > (8 if hurdle == "cash" else max(8, D(row["passive"])))
                       and ("100" not in hurdle or int(row["sales"]) >= 100)
                       and ("omissions" not in hurdle or min(D(row["no_best"]), D(row["no_asset"])) > 8)
                       for row in sub):
                    kept.append([name, omitted])
        result[hurdle] = kept
    (HERE / "Audit.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
