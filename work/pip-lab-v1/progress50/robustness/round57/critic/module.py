"""PIP-418 independent integer reconstruction of full archived accounts."""
import csv
import io
import json
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RECEIPT = "1e1ab86457fabdf50bdd54c87542abe53ab1f839061eb86922e9714631c79435"
PERIODS = "55e53a98c1e67c6b6149d05d490b5f3b177cadbb2898bd4139c2c39e80a4c8ca"
PINS = {
    "daily": "74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9",
    "r25": "da377de3f68d1d13aa03a43f44ed0e0b032cde79aa44936bd9453e4bfc09ee5c",
    "r27": "4dae1f42bc6f1bf52d2aac6e2b3e6a1dcdca05a9e3c0ef607e1ef166939300a7",
    "r29": "63e3afdafebb467b1db4d8470bcacf0bd840f6d14bf36842648d8f6256e34f48",
    "r31": "e06d66d14262b897021753085f917d180bb00085bdbd99063f5194de6ae4a95e",
    "r35": "37313d68258fd209ef537814fdf479a65a0ec4a4e10a313b32be1361ac52a623",
    "r37": "5bde6a05dde7eb42101d04f8d643d4a8c989ab5818f5dbf921ae2fc09e6a10ca",
    "r41": "49aa0544fc879b16d20231013eb15657630a85c3f84495aa5b9faa0c237fc907",
    "r43": "575cc2cd671556c51829d3a5f717ead492600ec01ebe097c9664cee97279a3dc",
    "r47": "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c",
    "r49": "8857b09fbea0ccbab1a55954dfa976aec81869ce709bb0861e47a7b805c4d282",
    "r51": "9d6234043d1b170e7c9915ef1d93db71996d5ffe5bac1cb1bc709e7db1a9c119",
    "r55": "4624f644c5a0966e07a5b8e88250743af36d4f34956dd994546eb35e2c8305e6",
}
PRIMARY = tuple(r for r in PINS if r not in {"r49", "r51", "r55"})
PAIRS = tuple(product(("kucoin", "binance"), ("0", "200")))
SCALE = 10**12
INITIAL = 8*SCALE
EDGES = tuple(datetime(year, month, 1, tzinfo=timezone.utc) for year, month in
              ((2025, 8), (2025, 12), (2026, 4), (2026, 8), (2026, 12)))


def require(ok, info):
    if not ok:
        raise ValueError(info)


def amount(text):
    require(re.fullmatch(r"-?[0-9]+(?:\.[0-9]{1,12})?", text), ("invalid amount", text))
    whole, _, digits = text.removeprefix("-").partition(".")
    return (-1 if text.startswith("-") else 1) * int(whole + digits.ljust(12, "0"))


def dollars(value):
    units, decimals = divmod(abs(value), SCALE)
    return ("-" if value < 0 else "") + f"{units}.{decimals:012d}"


def utc(text):
    require(re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:00Z", text), ("UTC hour", text))
    return datetime.fromisoformat(text)


def checked(path, pin):
    data = path.read_bytes()
    require(sha256(data).hexdigest() == pin, ("hash mismatch", path.name))
    return data


def full_ledgers(rule):
    source = rule == "daily"
    folder = ROOT / ("source" if source else "ideas/round" + rule[1:])
    manifest = folder / ("Receipt.json" if source else "Release.json")
    pins = json.loads(checked(manifest, PINS[rule]))["files"]
    tables = {}
    for name in ("Accounts.csv", "Sales.csv"):
        groups = {k: [] for k in PAIRS}
        stream = io.StringIO(checked(folder / name, pins[name]).decode("ascii"))
        for row in csv.DictReader(stream, strict=True):
            if row["window"] != "full":
                continue
            if source and (row["mode"] != "daily" or row["execution"] != row["signal"]):
                continue
            feed = row["signal"] if source else row["feed"]
            groups[feed, row["micro"]].append(row)
        tables[name] = groups
    for pair in PAIRS:
        account, = tables["Accounts.csv"][pair]
        yield "|".join((rule, *pair)), account, tables["Sales.csv"][pair]


def validate(account, sales, delay):
    require(int(account["sales"]) == len(sales) and account["missing"] == "0"
            and account["unresolved"] == "0" and not account.get("problem")
            and amount(account.get("outstanding_debit", "0")) == 0, "incomplete account")
    settled = INITIAL
    prior = None
    trades = []
    for s in sales:
        decision, entry, exit_time = (utc(s[k]) for k in ("decision", "entry", "exit"))
        require(EDGES[0] <= decision and (prior is None or prior < decision)
                and entry == decision + timedelta(hours=delay) and entry <= exit_time < EDGES[-1],
                ("invalid order or time", s["decision"]))
        debit, credit = amount(s["debit"]), amount(s["credit"])
        cap = amount(s["cap"])
        require(s["symbol"] and 0 < debit <= cap and cap*10 == min(62*SCALE//10, settled)
                and credit >= 0 and credit-debit == amount(s["net"]), ("terms", s["decision"]))
        settled += credit-debit
        require(settled == amount(s["settled"]), ("cash mismatch", s["decision"]))
        trades.append((entry, exit_time, s["symbol"], debit, credit))
        prior = exit_time
    require(settled == amount(account["cash"]) == amount(account.get("remaining_cash", account["cash"])),
            "terminal balance")
    return trades


def snapshots(trades):
    """Observe each balance immediately before the boundary, preserving open debits."""
    for edge in EDGES:
        pnl = Counter()
        free, locked, count = INITIAL, 0, 0
        for entry, sale, coin, debit, credit in trades:
            if entry < edge:
                free -= debit
                if sale < edge:
                    free += credit
                    pnl[coin] += credit-debit
                    count += 1
                else:
                    locked += debit
        require(free + locked == INITIAL + pnl.total(), ("balance", edge))
        yield free, locked, pnl, count


def blocks(trades):
    states = tuple(snapshots(trades))
    out = {}
    for name, before, after in zip("ABCD", states, states[1:]):
        free0, held0, prev, n0 = before
        free1, held1, curr, n1 = after
        signed = curr.copy()
        signed.subtract(prev)  # Counter subtraction by operator would discard losses.
        net = signed.total()
        require(free1-free0 == net + held0-held1, ("locked cash", name))
        leader = min((s for s in signed if signed[s] > 0),
                     key=lambda s: (-signed[s], s), default="")
        gain = signed[leader] if leader else 0
        out[name] = dict(sales=n1-n0, net=dollars(net), coin=leader, coin_net=dollars(gain),
                         residual=dollars(net-gain), free_change=dollars(free1-free0))
    return out


def analyze():
    summary = json.loads(checked(ROOT / "evidence/round51/Receipt.json", RECEIPT))
    periods = json.loads(checked(ROOT / "ops/Periods.json", PERIODS))
    out = {}
    for rule in PINS:
        for k, account, sales in full_ledgers(rule):
            trades = validate(account, sales, 2 if rule == "r51" else 1)
            out[k] = blocks(trades)
    require(len(out) == 52 and sum(map(len, out.values())) == 208, "coverage")
    primary = [v for k,v in out.items() if k.split("|")[0] in PRIMARY]
    require(len(primary) == summary["primary"]["cases_per_start"] == 40 and
            sum(sum(amount(b["net"]) for b in v.values()) > 0 for v in primary)
            == summary["primary"]["full_above_cash"], "primary endpoint")
    for rule in PRIMARY:
        bars = periods[rule.removeprefix("r")]["full"]["bars"]
        for name, bar in zip("ABCD", bars, strict=True):
            nets = [amount(out["|".join((rule, *pair))][name]["net"]) for pair in PAIRS]
            require((sum(x > 0 for x in nets), sum(x < 0 for x in nets), min(nets), max(nets)) ==
                    (bar["gain"], bar["loss"], amount(bar["minimum"]), amount(bar["maximum"])),
                    ("calendar comparison", rule, name))
    return out
