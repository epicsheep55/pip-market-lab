"""PIP-470 follow-up: exact cash arithmetic on 16 archived sale ledgers.

Add the credit and debit columns independently for the full ledger and the
ledger excluding the one frozen decision. No pricing or scheduling code.
"""

from collections import defaultdict
from decimal import Decimal
from fractions import Fraction as Q
from hashlib import sha256
from itertools import product
from pathlib import Path
import csv
import io
import json

LAB = Path(__file__).resolve().parents[4]
OLD = "relay128/ideas/"
NEW = "live33/ideas/"
REVIEW = "live33/challenge/"
KEY = ("window", "signal", "execution", "micro")
FEEDS = ("kucoin", "binance")
FEES = ("0", "200")
WINDOWS = ("full", "restart")
KEYS = tuple(product(WINDOWS, FEEDS, FEEDS, FEES))
EVENT = "2025-10-08T18:00Z"
BOOKED = {
    ("kucoin", "0"): ("0.0035", "0.6199688495", "0.9989430570"),
    ("kucoin", "200"): ("0.0034", "0.6024554538", "0.9702018268"),
    ("binance", "0"): ("0.0035", "0.6198287095", "0.5252756985"),
    ("binance", "200"): ("0.0034", "0.6023193178", "0.5100678214"),
}
EXITS = {"kucoin": ("time", "2025-10-11T19:00Z"), "binance": ("stop", "2025-10-10T21:00Z")}
PINS = {
    OLD + "Result.json": "9bddd56f5e683317c2ffa940a168661cac9bae0c13c821f2c3a12a880089f974",
    NEW + "Run.json": "a04a449f67fe1ad71676eca3209532460bf139326c55b997b28f6db856e92562",
    NEW + "event/Scope.md": "ae680c588f2c47f45cfa6b4a66458747cb9f07a4c32bf7db341af3912eabb442",
    NEW + "residual/event/Event.csv": "630cc07a89544ea28a4785de89f2d70fa83b40842c01f9473a141e6680787335",
    REVIEW + "Agreement.json": "25e4f1f8bbd04bcdcb528f83896e6827d6711aeeff094ee59815e9cecf4b5e9f",
    REVIEW + "Effects.json": "0ef03d429a6fc813e37d69f2215272587c6fb7fc72715c3629d0064ea78d00a6",
}


def require(ok, detail):
    if not ok:
        raise ValueError(f"Booked omission mismatch: {detail}")


def load(name, pin=None):
    with (LAB / name).open("rb") as stream:
        raw = stream.read(262144)
    require(len(raw) < 262144 and sha256(raw).hexdigest() == (pin or PINS[name]), name)
    text = raw.decode("utf-8-sig")
    if name.endswith(".json"):
        return json.loads(text)
    if name.endswith(".csv"):
        return list(csv.DictReader(io.StringIO(text, newline=""), strict=True))
    return text


def keyed(rows, fields, keys):
    table = {tuple(r[f] for f in fields): r for r in rows}
    require(len(table) == len(rows) and table.keys() == set(keys), ("unique keys", fields))
    return table


def money(q):
    value = Q(q)
    decimal = Decimal(value.numerator) / Decimal(value.denominator)
    require(Q(decimal) == value, "inexact decimal representation")
    return format(decimal, "f")


def contrasts(ledger, window, micro):
    kk, kb, bk, bb = [ledger[window, s, e, micro] for s, e in product(FEEDS, repeat=2)]
    # K minus B, holding the opposite input fixed at the suffix source.
    sig_k, sig_b = kk - bk, kb - bb
    exe_k, exe_b = kk - kb, bk - bb
    result = dict(signal_k=sig_k, signal_b=sig_b, execution_k=exe_k, execution_b=exe_b,
                  signal_average=(sig_k + sig_b) / 2, execution_average=(exe_k + exe_b) / 2,
                  diagonal=kk - bb, interaction=sig_k - sig_b)
    require(result["interaction"] == exe_k - exe_b and
            result["signal_average"] + result["execution_average"] == kk - bb, (window, micro))
    return {f: money(v) for f, v in result.items()}


def verify():
    load(NEW + "event/Scope.md")
    original, run = load(OLD + "Result.json"), load(NEW + "Run.json")
    agreement, effects = load(REVIEW + "Agreement.json"), load(REVIEW + "Effects.json")
    require(agreement["complete"] and agreement["all_durations_matched"] and
            agreement["all_purchase_terms_matched"] and agreement["matched"] == 16, "agreement")
    require(effects["agreement"] == PINS[REVIEW + "Agreement.json"] and
            run["old"] == PINS[OLD + "Result.json"], "receipt linkage")
    for doc in (original, run, agreement, effects):
        require(doc["missing"] == doc["unresolved"] == 0, "incomplete input")
    before_cases = keyed(effects["cases"], ("window", "micro"), product(WINDOWS, FEES))
    for name in ("Sales.csv", "Results.csv"):
        require(agreement["inputs"][NEW + name] == run["files"][name], name)
    report = keyed(load(NEW + "Results.csv", run["files"]["Results.csv"]), KEY, KEYS)
    old_cases = keyed(original["case_results"], ("window", "feed", "micro"), product(WINDOWS, FEEDS, FEES))
    schedule = [r for r in load(OLD + "breadth/Schedule.csv", original["files"]["breadth/Schedule.csv"])
                if r["decision"] == EVENT]
    require(len(schedule) == 2 and {r["feed"] for r in schedule} == set(FEEDS) and
            all((r["symbol"], r["hours"], r["rising"]) == ("ZEC", "72", "7") for r in schedule),
            "event schedule")

    groups = defaultdict(list)
    for source, receipt in ((OLD, original), (NEW, run)):
        ledger = load(source + "Sales.csv", receipt["files"]["Sales.csv"])
        require(len(ledger) == 564, source)
        for row in ledger:
            signal = row["feed"] if source == OLD else row["signal"]
            execution = row.get("execution", signal)
            key = row["window"], signal, execution, row["micro"]
            require(key in report and (signal == execution) == (source == OLD), ("identity", key))
            require(Q(row["credit"]) - Q(row["debit"]) == Q(row["net"]), ("sale", key, row["decision"]))
            groups[key].append(row)
    require(groups.keys() == set(KEYS), "ledger keys")

    def settled(rows):
        return 8 + sum(Q(r["credit"]) for r in rows) - sum(Q(r["debit"]) for r in rows)

    accounts, before, after, event = [], {}, {}, {}
    for key in KEYS:
        window, signal, execution, fee = key
        rows, summary = groups[key], report[key]
        require(summary["missing"] == summary["unresolved"] == "0" and
                len({r["decision"] for r in rows}) == len(rows) == int(summary["sales"]), ("sales", key))
        hits = [r for r in rows if r["decision"] == EVENT]
        require(len(hits) == int(window == "full"), ("event presence", key))
        if hits:
            row, = hits
            require((row["symbol"], row["entry"], row.get("hours", "72")) ==
                    ("ZEC", "2025-10-08T19:00Z", "72"), ("event entry", key))
            require((row["reason"], row["exit"]) == EXITS[execution], ("event exit", key))
            require(tuple(Q(row[f]) for f in ("units", "debit", "credit")) ==
                    tuple(map(Q, BOOKED[execution, fee])), ("event amounts", key))
        before[key] = settled(rows)
        after[key] = settled([r for r in rows if r["decision"] != EVENT])
        event[key] = settled(hits) - 8
        require(before[key] == Q(summary["cash"]) == Q(rows[-1]["settled"]) and
                after[key] == before[key] - event[key], ("closing cash", key))
        if signal == execution:
            prior = old_cases[window, signal, fee]
            require(Q(prior["cash"]) == before[key] and int(prior["sales"]) == len(rows), ("diagonal", key))
        accounts.append(dict(**dict(zip(KEY, key)), sales=len(rows), cash=money(before[key]),
                             event_count=len(hits), event_net=money(event[key]), without_event=money(after[key])))

    changes = []
    for scope in product(WINDOWS, FEES):
        old, new = contrasts(before, *scope), contrasts(after, *scope)
        require(old == before_cases[scope]["changes_usd"], ("original contrasts", scope))
        require(all(old[f] == new[f] for f in ("signal_k", "signal_b", "signal_average", "interaction")),
                ("fixed execution", scope))
        require((old == new) == (scope[0] == "restart"), ("restart unchanged", scope))
        changes.append(dict(window=scope[0], micro=scope[1], before=old, after=new))

    published = load(NEW + "residual/event/Event.csv")
    pairs = keyed(published, ("signal", "micro"), product(FEEDS, FEES))
    for (signal, fee), row in pairs.items():
        k, b = [("full", signal, e, fee) for e in FEEDS]
        gap, delta, left = before[k] - before[b], event[k] - event[b], after[k] - after[b]
        for field, value in (("before", gap), ("kucoin_net", event[k]), ("binance_net", event[b]),
                             ("delta", delta), ("remaining", left)):
            require(Q(row[field]) == value, (signal, fee, field))
        # Only the published share has finite display precision. Use exact rationals up to this point.
        require(gap > 0 and round(delta / gap, 12) == Q(row["share"]) and
                int(row["positive"]) == (left > 0) and row["restart_count"] == "0", ("publication", signal, fee))
    return dict(accounts=accounts, effects=changes, published=published, fresh_sales=0)


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
