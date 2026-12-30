"""Independent 95/5 check from settled debit and credit entries. No account replay."""
from collections import Counter, defaultdict
import csv
from hashlib import file_digest
import io
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ADDED = ROOT / "affordable"
PINS = {
    ROOT: "3181271b92f44e4d6397708c9d88c4ef3ac3e1e2587c0c00ad4bf245f183fd70",
    ADDED: "cd066df113e49e0ca83a446bb04c6f1569ded1e688869cc6cafcaa34f01a44b1",
}
SETTINGS = (0, 200, 310, 3100)
UNIT = 10**12
BASE = 8 * UNIT


def money(text):
    sign = -1 if text.startswith("-") else 1
    whole, _, tail = text.removeprefix("-").partition(".")
    assert whole.isdigit() and (not tail or tail.isdigit()) and len(tail) <= 12
    return sign * (int(whole) * UNIT + int(tail.ljust(12, "0")))


def fmt(n, digits=12):
    whole, part = divmod(abs(n), 10**digits)
    return ("-" if n < 0 else "") + f"{whole}.{part:0{digits}d}"


def checked(path, wanted):
    with path.open("rb") as source:
        assert file_digest(source, "sha256").hexdigest() == wanted, path
    return path


def load_receipts():
    for base, pin in PINS.items():
        agreement = json.loads(checked(base / "Agreement.json", pin).read_bytes())
        if base == ROOT:
            receipt = json.loads(checked(base / "Screen.json", agreement["sha"]["Screen.json"]).read_bytes())
            assert receipt["distinct"] == 25 and not receipt["reuse"]
            assert receipt["accounts"] == agreement["sha"]["Accounts.csv"]
            files = {"Accounts.csv": receipt["accounts"], "Sales.csv": receipt["trades"]}
        else:
            assert agreement["match"]
            receipt = json.loads(checked(base / "Receipt.json", agreement["receipt"]).read_bytes())
            files = receipt["files"]
        for name in ("Accounts.csv", "Sales.csv"):
            checked(base / name, files[name])


def rows(filename):
    for base, period, full, name in ((ROOT, "span", "all", "rule"),
                                    (ADDED, "period", "later", "strategy")):
        with (base / filename).open(encoding="ascii", newline="") as stream:
            for row in csv.DictReader(stream):
                if row[period] == full:
                    label = row[name] if base == ROOT else "affordable/" + row[name]
                    yield (int(row["micro"]), label), row


def certificate(contributions, a, b):
    # Direct sums of surviving dollars. The final integer has 14 decimal places.
    exclude_a = sum(net for coin, net in contributions.items() if coin != a)
    exclude_b = sum(net for coin, net in contributions.items() if coin != b)
    return exclude_a, exclude_b, 95 * exclude_a + 5 * exclude_b


def reconstruct():
    account_rows = list(rows("Accounts.csv"))
    accounts = dict(account_rows)
    assert len(accounts) == len(account_rows) == 29 * 4
    assert len({k for _, k in accounts}) == 29
    sales, contributions, last_exit, control = Counter(), defaultdict(Counter), {}, defaultdict(list)
    for key, row in rows("Sales.csv"):
        assert key in accounts
        assert last_exit.get(key, "") < row["decision"] < row["entry"] <= row["exit"]
        assert "2025-08-01" <= row["decision"] < row["exit"] < "2026-12-28"
        last_exit[key] = row["exit"]
        net = money(row["credit"]) - money(row["debit"])
        assert net == money(row["net"])
        contributions[key][row["symbol"]] += net
        assert BASE + sum(contributions[key].values()) == money(row["settled"])
        sales[key] += 1
        if key[1] in ("robustness/omit_jump", "affordable/usual"):
            control[key].append(tuple(row[f] for f in ("decision", "symbol", "entry", "exit",
                                                       "units", "debit", "credit")))
    assert set(sales) == set(accounts)
    for key, account in accounts.items():
        assert sales[key] == int(account["sales"])
        assert int(account["missing"]) == int(account["unresolved"]) == 0
        total = sum(contributions[key].values())
        peak = max(0, *contributions[key].values())
        assert total == money(account["total_net"]) == money(account["cash"]) - BASE
        assert peak == money(account["asset_gain"])
        assert BASE + total - peak == money(account["no_asset"])
    for micro in SETTINGS:
        assert control[micro, "robustness/omit_jump"] == control[micro, "affordable/usual"]
        del contributions[micro, "affordable/usual"]
    print("Sale rows reconciled", sum(sales.values()), "kept", sum(sales[k] for k in contributions))
    return {k: (sales[k], certificate(v, "ZEC", "SOL")) for k, v in contributions.items()}


def synthetic():
    # Invented assets. Each individual ledger fails when its own winner is deleted.
    a = {"A": money("0.60") - money("0.50"), "B": money("0.48") - money("0.50")}
    b = {"A": money("0.48") - money("0.50"), "B": money("0.60") - money("0.50")}
    first, second = (certificate(book, "A", "B") for book in (a, b))
    assert min(first[:2]) == min(second[:2]) == money("-0.02")
    assert first[2] == -14 * UNIT // 10 and second[2] == 94 * UNIT // 10
    # Use doubled units to keep the 50/50 test exact.
    combined = {s: a[s] + b[s] for s in ("A", "B")}
    result = certificate(combined, "A", "B")
    assert sum(combined.values()) == 2 * money("0.08")
    assert result[:2] == (2 * money("0.04"),) * 2
    assert result[2] == first[2] + second[2] == 200 * money("0.04")
    print("Invented 50/50 mix survives either deletion by $0.04.")


def report(outcomes):
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(("micro", "label", "sales", "net_without_ZEC", "net_without_SOL", "weighted_net"))
    assert len(outcomes) == 112
    for micro in SETTINGS:
        ordered = sorted((vals[2], label, count, vals[0], vals[1])
                         for (fee, label), (count, vals) in outcomes.items() if fee == micro)
        assert len(ordered) == 28
        print(micro, "negative", sum(row[0] < 0 for row in ordered),
              "min", fmt(ordered[0][0], 14), ordered[0][1],
              "max", fmt(ordered[-1][0], 14), ordered[-1][1])
        for value, label, count, z, s in ordered:
            assert 100 * min(z, s) <= value <= 100 * max(z, s)
            writer.writerow((micro, label, count, fmt(z), fmt(s), fmt(value, 14)))
            if value >= 0:
                print("Nonnegative", label, fmt(z), fmt(s), fmt(value, 14))
    return buf.getvalue().encode("ascii")


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode
    assert sys.argv[1:] in (["record"], ["verify"])
    load_receipts()
    synthetic()
    data = report(reconstruct())
    file = HERE / "Bounds.csv"
    if sys.argv[1] == "record":
        with file.open("xb") as output:
            output.write(data)
    assert file.read_bytes() == data
