"""Read only the four released full-span ledgers. All money in trillionths of a dollar."""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
import sys

assert sys.version_info[:2] == (3, 12) and __debug__
base = Path(__file__).resolve().parents[3]
scale = 10**12
start = 8 * scale
rules = ("robustness/omit_jump", "costs/impulse")
groups = {(name, level): [] for name in rules for level in ("0", "200")}


def money(s):
    whole, _, frac = s.lstrip("-").partition(".")
    assert len(frac) <= 12
    return (-1 if s.startswith("-") else 1) * int(whole + frac.ljust(12, "0"))


def fmt(n):
    return ("-" if n < 0 else "") + f"{abs(n)//scale}.{abs(n)%scale:012d}"


def selected(filename):
    with (base / filename).open(encoding="utf-8", newline="") as inp:
        for row in csv.DictReader(inp):
            key = row["rule"], row["micro"]
            if row["span"] == "all" and key in groups:
                yield key, row


def read(name):
    return json.loads((base / name).read_text(encoding="utf-8"))


screen, freeze = read("Screen.json"), read("Freeze.json")
hashes = {"Screen.json": "6cb3ac9db5a2fd5c2bc17a130658b637c8f54af98f36f14558e00ac4038ebf30",
          "Freeze.json": screen["seal"], "Sales.csv": screen["trades"], "Accounts.csv": screen["accounts"]}
hashes.update({f"{r}/rule.py": freeze["rules"][r] for r in rules})
for name, wanted in hashes.items():
    with (base / name).open("rb") as inp:
        assert hashlib.file_digest(inp, "sha256").hexdigest() == wanted, name
assert hashes["Screen.json"] == read("Agreement.json")["sha"]["Screen.json"]
accounts = list(selected("Accounts.csv"))
assert len(accounts) == len(groups) and dict(accounts).keys() == groups.keys()
for key, sale in selected("Sales.csv"):
    groups[key].append(sale)
print(len(hashes), "hashes,", sum(map(len, groups.values())), "sales")
for key, account in sorted(accounts):
    name, level = key
    rows, by_coin, gains = groups[key], Counter(), []
    last, balance = "", start
    for sale in rows:
        net = money(sale["credit"]) - money(sale["debit"])
        balance += net
        assert net == money(sale["net"]) and balance == money(sale["settled"])
        assert last < sale["entry"] <= sale["exit"]
        last = sale["exit"]
        gains.append(net)
        by_coin[sale["symbol"]] += net
    leader, gain = by_coin.most_common(1)[0]
    outside = sum(x for row, x in zip(rows, gains) if row["symbol"] != leader)
    assert by_coin.most_common(2)[1][1] < gain and gain > 0 > outside
    assert balance == start + outside + gain
    assert int(account["sales"]) == len(rows) and int(account["assets"]) == len(by_coin)
    expected = dict(total_net=sum(gains), cash=balance, best=max(gains), asset_gain=gain,
                    no_asset=start+outside, no_best=balance-max(gains))
    assert all(money(account[k]) == v for k, v in expected.items())
    # First retained share that beats cash at six decimal places in percent.
    ticks = 100_000_000
    first = (-outside * ticks) // gain + 1
    assert (first - 1) * gain <= -outside * ticks < first * gain
    assert start + outside + (-outside + 1) > start == start + outside + (-outside)
    best = sorted(range(len(gains)), key=lambda i: -gains[i])
    assert gains[best[4]] > 0
    kept = []
    for n in (1, 2, 3, 5):
        leftover = start + sum(x for i, x in enumerate(gains) if i not in best[:n])
        assert leftover == balance - sum(gains[i] for i in best[:n])
        kept.append(leftover)
    result = screen["checks"][name]
    flags = result["conditions"][level]
    own = dict(sales=len(rows) >= 100, full=balance > max(start, money(account["passive"])),
               no_asset=outside > 0, no_best=kept[0] > start)
    assert all(flags[k] == v for k, v in own.items())
    assert not int(account["missing"]) and not int(account["unresolved"])
    assert {k for k, value in flags.items() if not value} == {"no_asset"} and not result["qualified"]
    print(name, level, len(rows), "sales", leader, "gain", fmt(gain), "without", fmt(start+outside),
          "must retain >", fmt(-outside), "first 6dp %", f"{first//10**6}.{first%10**6:06d}",
          "without top 1/2/3/5", *(fmt(x) for x in kept), "only no_asset fails")
