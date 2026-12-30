"""Read-only reconstruction of the PIP-443 maximum threshold from archived sales."""
import csv
import hashlib
import io
from datetime import datetime
from decimal import Decimal
from pathlib import Path

IDEAS = Path(__file__).resolve().parents[3] / "progress50/ideas"
UNIT = 10**12
LEDGERS = {
    24: (47, "6A93D440FD03E8D3FD3BF6F33364E21EEE71F606098C48547873193111BA87F7"),
    48: (61, "FA94F2BB44895C41AE89214F1019A759713CDBB3E629C1076462967CC55FD170"),
    72: (59, "09368BB6DAF5D03EBB0F779C7E8D3EE480077DC820F68FD3FACA53BB04D3C19F"),
}
SUMMARY_HASH = "4FCBDC93608C1E1350706C4471392641F21F0C39C19F6C29F2A33081F2D87FBC"


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def full_rows(name, digest):
    data = (IDEAS / name).read_bytes()
    check(hashlib.sha256(data).hexdigest().upper() == digest, name)
    for row in csv.DictReader(io.StringIO(data.decode("utf-8-sig"))):
        if row["window"] == "full":
            yield row


def units(value):
    amount = Decimal(value) * UNIT
    check(amount == int(amount), "precision")
    return int(amount)


def columns():
    vectors = {}
    for hours, (study, digest) in LEDGERS.items():
        for row in full_rows(f"round{study}/Sales.csv", digest):
            key = (hours, row["feed"], int(row["micro"]))
            vector, counts = vectors.setdefault(key, ([0] * 16, [0] * 16))
            sold = datetime.strptime(row["exit"], "%Y-%m-%dT%H:%MZ")
            index = 12 * (sold.year - 2025) + sold.month - 8
            check(0 <= index < 16, "sale outside period")
            net = units(row["net"])
            check(units(row["credit"]) - units(row["debit"]) == net, "net")
            vector[index] += net
            counts[index] += 1
            check(units(row["settled"]) == 8 * UNIT + sum(vector), "sale balance")
    verified = {}
    for row in full_rows("round61/Durations.csv", SUMMARY_HASH):
        key = (int(row["hours"]), row["feed"], int(row["micro"]))
        vector, counts = vectors[key]
        check(key not in verified, "duplicate summary")
        check(sum(counts) == int(row["sales"]), "sales")
        check(counts.count(0) == int(row["empty_months"]), "empty months")
        check(sum(vector) == units(row["net"]) == units(row["cash"]) - 8 * UNIT, "profit")
        check(max(vector) == units(row["month_net"]), "best month")
        verified[key] = vector
    check(len(verified) == len(vectors) == 12, "family size")
    return verified


def masks(vector, threshold):
    """Start at sum(abs(profit)), then enumerate affordable sign reversals."""
    order = sorted(range(len(vector)), key=lambda i: -abs(vector[i]))
    best = sum(map(abs, vector))
    first = sum(1 << i for i, value in enumerate(vector) if value < 0)

    def visit(position, mask, score):
        if score < threshold:
            return
        if position == len(order):
            yield mask, score
            return
        i = order[position]
        yield from visit(position + 1, mask, score)
        yield from visit(position + 1, mask ^ (1 << i), score - 2 * abs(vector[i]))

    return dict(visit(0, first, best))


def main():
    check(masks([2, -1, 0], 1) == {2: 3, 6: 3, 0: 1, 4: 1}, "zero and ties")
    check(masks([-2, 1], 4) == {}, "upper bound")
    vectors = columns()
    threshold = max(map(sum, vectors.values()))
    limits = {key: masks(vector, threshold) for key, vector in vectors.items()}
    maxima = {}
    for key, hits in limits.items():
        for mask, score in hits.items():
            maxima[mask] = max(maxima.get(mask, score), score)
        print(key, "profit", sum(vectors[key]), "upper", sum(map(abs, vectors[key])),
              "hits", len(hits), "unique", len(hits.keys() - set().union(
                  *(s for k, s in limits.items() if k != key))))
    check(maxima[0] == threshold, "observed mask")
    ties = sum(score == threshold for score in maxima.values())
    denominator = 2 ** len(next(iter(vectors.values())))
    check((threshold, len(maxima), ties, denominator) ==
          (2206966570476, 1797, 1, 65536), "global count mismatch")
    leader = (72, "kucoin", 0)
    check(len(limits[leader]) == 1795, "single account count")
    extra = maxima.keys() - limits[leader].keys()
    check(extra == {0xA1B1, 0xE1B1}, "additional masks")
    for mask in sorted(extra):
        direct = {key: sum((-x if mask >> i & 1 else x) for i, x in enumerate(vector))
                  for key, vector in vectors.items()}
        check(max(direct.values()) == maxima[mask], "direct sum")
        qualifying = sorted(key for key, score in direct.items() if score >= threshold)
        expected_fees = [0] if mask == 0xA1B1 else [0, 200]
        check(qualifying == [(48, "kucoin", fee) for fee in expected_fees], "wrong qualifiers")
        print("additional mask", hex(mask), "qualifiers", qualifying)
    print("threshold", threshold, "inclusive", len(maxima), "strict", len(maxima) - ties,
          "ties", ties, "denominator", denominator, "fraction", Decimal(len(maxima)) / denominator)


if __name__ == "__main__":
    main()
