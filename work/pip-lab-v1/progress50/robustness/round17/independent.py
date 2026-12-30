"""Independent settlement-window arithmetic, limited to the twelve specified ledgers."""
from collections import deque
import csv
from datetime import datetime
from decimal import Decimal
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RECEIPTS = {
    "continuation": "7f7de6894280abab20546e6508650d13a84022c5e34d9c88a42b29dca1db082f",
    "support": "d9f79f605e321de5083c6d04c6fa45506df03dc7f08002d3b5bb0ce8e531561f",
}
SCALE = 10**12
SIZE = 100
TESTS = ("net", "no_best", "no_asset")


def checked(path, digest):
    with path.open("rb") as inp:
        assert hashlib.file_digest(inp, "sha256").hexdigest() == digest, path
    return path


def integer(text):
    a, b = Decimal(text).as_integer_ratio()
    value, remainder = divmod(a * SCALE, b)
    assert remainder == 0, text
    return value


def ledgers(directory):
    base = ROOT / directory
    stamp = checked(base / "Receipt.json", RECEIPTS[directory])
    pins = json.loads(stamp.read_text(encoding="utf8"))["files"]
    groups = {(p, m): [] for p in ("early", "later", "recent") for m in ("0", "200")}
    accounts = {}
    for filename in ("Accounts.csv", "Sales.csv"):
        with checked(base / filename, pins[filename]).open(encoding="ascii", newline="") as src:
            for row in csv.DictReader(src):
                key = row["period"], row["micro"]
                if key not in groups or (directory == "support" and row["strategy"] != "plurality"):
                    continue
                if filename == "Accounts.csv":
                    assert key not in accounts and row["unresolved"] == "0" and row.get("missing", "0") == "0"
                    accounts[key] = row
                else:
                    groups[key].append(row)
    assert accounts.keys() == groups.keys()
    for key, sales in groups.items():
        yield key, accounts[key], sales


def rolling(account, rows):
    n = len(rows)
    assert n == int(account["sales"])
    prefix = {s["symbol"]: [0] for s in rows}
    assert len(prefix) == int(account["assets"]) and "" not in prefix
    totals = [0]
    last_exit = ""
    # Monotone queue for the largest positive individual contribution.
    leaders = deque()
    observations = {test: [] for test in TESTS}
    for i, sale in enumerate(rows):
        for key in ("decision", "entry", "exit"):
            datetime.strptime(sale[key], "%Y-%m-%dT%H:%MZ")
        assert last_exit < sale["decision"] < sale["entry"] <= sale["exit"]
        last_exit = sale["exit"]
        gain = integer(sale["credit"]) - integer(sale["debit"])
        assert gain == integer(sale["net"])
        totals.append(totals[-1] + gain)
        assert 8 * SCALE + totals[-1] == integer(sale["settled"])
        for symbol, cumulative in prefix.items():
            cumulative.append(cumulative[-1] + (gain if sale["symbol"] == symbol else 0))
        left = i + 1 - SIZE
        while leaders and leaders[0][0] < left:
            leaders.popleft()
        if gain > 0:
            while leaders and leaders[-1][1] < gain:
                leaders.pop()
            leaders.append((i, gain))
        if left >= 0:
            total = totals[i+1] - totals[left]
            contributions = [p[i+1] - p[left] for p in prefix.values()]
            assert total == sum(contributions)
            observations["net"].append(total)
            observations["no_best"].append(total - (leaders[0][1] if leaders else 0))
            observations["no_asset"].append(total - max([0] + contributions))
    assert 8 * SCALE + totals[-1] == integer(account["cash"])
    if "total_net" in account:
        assert totals[-1] == integer(account["total_net"])
    for test, values in observations.items():
        assert len(values) == max(0, n - SIZE + 1)
        if not values:
            yield test, (n, 0, None, None, None, None, None)
            continue
        first = values.index(min(values))
        yield test, (n, len(values), sum(value > 0 for value in values),
                     Decimal(values[first]).scaleb(-12), Decimal(max(values)).scaleb(-12),
                     rows[first]["exit"], rows[first+SIZE-1]["exit"])


def independent():
    if not __debug__:
        raise RuntimeError("Verification requires assertions")
    result = {}
    for source, method in (("continuation", "continuation"), ("support", "plurality")):
        for (period, micro), account, rows in ledgers(source):
            for test, fields in rolling(account, rows):
                result[method, period, micro, test] = fields
    assert len(result) == 36
    return result


if __name__ == "__main__":
    for key, fields in independent().items():
        print(*key, *fields)
