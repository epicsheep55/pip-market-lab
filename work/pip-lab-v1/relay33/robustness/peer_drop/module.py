"""Apply the sole PIP-447 UTC week to PIP-440's recorded settlements."""
import csv
from datetime import datetime, timedelta
from decimal import Decimal as D, localcontext
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3] / "relay128"


def _read(name, digest):
    raw = (ROOT / name).read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError("Changed evidence: " + name)
    return raw.decode("utf-8")


def _key(row):
    return "|".join(row[k] for k in ("window", "feed", "micro"))


def _subtract(account, rows, start):
    if account["missing"] != "0" or account["unresolved"] != "0" or D(account["outstanding_debit"]):
        raise ValueError("Incomplete evidence")
    end = start + timedelta(hours=168)
    balance, interval = D(8), D(0)
    members = []
    for row in rows:
        value = D(row["net"])
        if not value.is_finite() or D(row["credit"]) - D(row["debit"]) != value:
            raise ValueError("Invalid settlement")
        balance += value
        if balance != D(row["settled"]):
            raise ValueError("Recorded running balance disagrees")
        if start <= datetime.fromisoformat(row["exit"]) < end:
            members.append({k: row[k] for k in ("symbol", "entry", "exit", "net")})
            interval += value
    if int(account["sales"]) != len(rows) or D(account["cash"]) != balance:
        raise ValueError("Closing cash or sale count mismatch")
    return dict(cash=account["cash"], net=format(interval, "f"),
                remaining=format(balance - interval, "f"), count=len(members), members=members)


def analyze():
    joint = json.loads(_read("operator/Joint.json", "2961cd1fca884128144a2434abb4c7eb532913a259c21239496cb34567290e5a"))
    start = datetime.fromisoformat(joint["shared_start_utc"])
    accounts = list(csv.DictReader(StringIO(_read("ideas/Accounts.csv",
        "06ecbeac7264035a7f3dbc4fe8f74ba0d8e804d20389868efdFA98aa2175595a".lower()))))
    groups = {"|".join(keys): [] for keys in product(("full", "restart"), ("kucoin", "binance"), ("0", "200"))}
    if len(accounts) != 8 or {_key(r) for r in accounts} != set(groups):
        raise ValueError("Account coverage mismatch")
    for sale in csv.DictReader(StringIO(_read("ideas/Sales.csv",
            "ec03c53e758fe0e4b64aa0582836aef7e49e5b9f831968fe38f7ca7926bba40f"))):
        groups[_key(sale)].append(sale)
    with localcontext() as ctx:
        ctx.prec = 60
        return {_key(a): _subtract(a, groups[_key(a)], start) for a in accounts}
