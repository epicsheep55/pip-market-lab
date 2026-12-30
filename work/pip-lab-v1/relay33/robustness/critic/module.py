"""PIP-451. Retain only original debit/credit pairs settled outside the pinned week."""
import csv
from datetime import datetime, timedelta
from fractions import Fraction as F
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3] / "relay128"
JOINT = "2961cd1fca884128144a2434abb4c7eb532913a259c21239496cb34567290e5a"
AGREEMENT = "695ea17e93b18e7a034bd4ea28aa9576a4865d387b4545e98c291e35a98f4bd0"
CASES = tuple("|".join(k) for k in product(("full","restart"), ("kucoin","binance"), ("0","200")))


def need(ok, detail):
    if not ok:
        raise ValueError(detail)


def pin(path, digest):
    b = (ROOT/path).read_bytes()
    need(sha256(b).hexdigest() == digest, ("digest", path))
    return b


def group(path, digest):
    groups = {k: [] for k in CASES}
    for row in csv.DictReader(StringIO(pin(path,digest).decode("ascii")), strict=True):
        groups["|".join(row[c] for c in ("window","feed","micro"))].append(row)
    return groups


def dollars(q):
    n = q*10**12
    need(n.denominator == 1, "dollar precision")
    whole, part = divmod(abs(int(n)), 10**12)
    return ("-" if q < 0 else "")+f"{whole}.{part:012d}"


def retained(rows, account, start):
    end = start + timedelta(days=7)
    need(not account["problem"] and all(F(account[k]) == 0 for k in
         ("missing","unresolved","outstanding_debit")) and len(rows) == int(account["sales"]),
         "incomplete account")
    paid = received = F(0)
    cash = F(8)
    previous = None
    removed = entry_mismatches = at_start = at_end = 0
    for row in rows:
        entry, exit_time = (datetime.fromisoformat(row[k]) for k in ("entry","exit"))
        need(entry <= exit_time and (previous is None or previous < entry), "chronology")
        previous = exit_time
        debit, credit = F(row["debit"]), F(row["credit"])
        need(0 < debit <= cash and credit > 0 and credit-debit == F(row["net"]), "settlement")
        cash += credit-debit
        need(cash == F(row["settled"]), "recorded running cash")
        if exit_time < start or exit_time >= end:
            paid += debit
            received += credit
        else:
            removed += 1
        entry_mismatches += (start <= entry < end) != (start <= exit_time < end)
        at_start += exit_time == start
        at_end += exit_time == end
    need(cash == F(account["cash"]) == F(account["remaining_cash"]), "closing cash")
    remaining = F(8) + received - paid
    result = dict(cash=dollars(cash), net=dollars(cash-remaining), remaining=dollars(remaining),
                  count=removed)
    return result, (entry_mismatches, at_start, at_end)


def verify():
    joint = json.loads(pin("operator/Joint.json", JOINT))
    manifest = json.loads(pin("ideas/Agreement.json", AGREEMENT))
    receipt = json.loads(pin("ideas/critic/Receipt.json", manifest["independent"]))
    need(joint["study"] == "PIP-447" and manifest["study"] == "PIP-440"
         and not manifest["missing"] and not manifest["unresolved"]
         and receipt["files"] == manifest["critic"], "original evidence")
    start = datetime.fromisoformat(joint["shared_start_utc"])
    need(start == datetime.fromisoformat("2026-08-19T02:00Z"), "pinned week")
    sales = group("ideas/critic/Sales.csv", receipt["files"]["Sales.csv"])
    accounts = group("ideas/Accounts.csv", manifest["files"]["Accounts.csv"])
    need(sum(map(len,sales.values())) == manifest["verified"]["Sales"] == 564, "sales count")
    results, checks = {}, {}
    for key in CASES:
        account, = accounts[key]
        results[key], checks[key] = retained(sales[key], account, start)
    return results, checks


def analyze():
    return verify()[0]
