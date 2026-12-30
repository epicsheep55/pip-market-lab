"""Read only the new later ledgers and the prior fixed bounds. Python 3.12 -B."""
from collections import Counter
import csv
from fractions import Fraction
import hashlib
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[2]
PINS = {
    "feasible/Accounts.csv": "3bccf9850494eb1c83adab06087b163367d1f29483fd9f6cc370c39df81ca819",
    "feasible/Sales.csv": "74ab84d5af237b6bece50a836f07a043a779b0a0f9bf28086cadd36f58ba72c7",
    "mix/Result.json": "0ba69d1f4a626ba084e076cc031f3109e6cac0940569d4e868e1895640d850db",
}
UNIT = 10**12


def money(text):
    value = Fraction(text) * UNIT
    assert value.denominator == 1
    return value.numerator


def selected(filename, keys):
    with (BASE / "feasible" / filename).open(encoding="ascii", newline="") as src:
        for row in csv.DictReader(src):
            key = row["mode"], row["micro"]
            if row["period"] == "later" and key in keys:
                yield key, row


def independent():
    if not __debug__:
        raise RuntimeError("Verification requires assertions")
    for file, pin in PINS.items():
        with (BASE / file).open("rb") as inp:
            assert hashlib.file_digest(inp, "sha256").hexdigest() == pin, file
    bounds = json.loads((BASE / "mix/Result.json").read_text(encoding="utf8"))["tests"]
    books = {(mode, fee): [] for mode in ("daily", "continuation") for fee in ("0", "200")}
    accounts = list(selected("Accounts.csv", books))
    assert len(accounts) == 4 and dict(accounts).keys() == books.keys()
    for key, row in selected("Sales.csv", books):
        books[key].append(row)
    output = {}
    for key, account in accounts:
        rows = books[key]
        assert account["unresolved"] == account["missing"] == "0"
        assert len(rows) == int(account["sales"])
        gain_by_asset = Counter()
        values, last_exit = [], ""
        for row in rows:
            assert last_exit < row["decision"] < row["entry"] <= row["exit"]
            last_exit = row["exit"]
            gain = money(row["credit"]) - money(row["debit"])
            assert gain == money(row["net"])
            gain_by_asset[row["symbol"]] += gain
            values.append(gain)
        total = sum(values)
        assert total == sum(gain_by_asset.values()) == money(account["cash"]) - 8 * UNIT
        assert total == money(account["gross"]) - money(account["cost"])
        assert sum(n > 0 for n in values) == int(account["positive"])
        assert max(values) == money(account["best"]) == money(account["cash"]) - money(account["no_best"])
        assert gain_by_asset.most_common(1) == [(account["top"], money(account["asset"]))]
        assert total - max(gain_by_asset.values()) == money(account["no_asset"]) - 8 * UNIT
        without = []
        for excluded in ("ZEC", "SOL"):
            remaining = sum(v for symbol, v in gain_by_asset.items() if symbol != excluded)
            assert remaining == total - gain_by_asset[excluded]
            without.append(Fraction(remaining, UNIT))
        z, s = without
        fixed = bounds[key[1]]
        weight = Fraction(fixed["weight_zec"])
        assert 0 < weight < 1
        simple = (19 * z + s) / 20
        tight = s + weight * (z - s)
        assert simple <= Fraction(fixed["simple"]), (key, "simple", simple)
        assert tight <= Fraction(fixed["upper"]), (key, "upper", tight)
        output[key] = (z, s, simple, tight)
    return output


if __name__ == "__main__":
    for name, amounts in independent().items():
        print(*name, *(str(v) for v in amounts))
