"""PIP-442. Reconcile archived 72-hour sales. No pricing, new trades or writes."""
from collections import Counter, defaultdict
import csv
from datetime import datetime, timedelta
from decimal import Decimal as D, Inexact, localcontext
import hashlib
import io
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
IDEAS = HERE.parents[2] / "progress50/ideas"
PIN = {
    "round59/Accounts.csv": "b7fdef82dd4f5fae0d9d08c4c98c3e5af2f09daadea77a166509b78408210a74",
    "round59/Reviews.csv": "76978f84cf988dd79cfb03e5e3d3a46b41fb615b673806fdc989002f554eec5a",
    "round59/Sales.csv": "09368bb6daf5d03ebb0f779c7e8d3ee480077dc820f68fd3faca53bb04d3c19f",
    "round59/critic/Sales.csv": "e3e08a1779bd80834e68d368d722493afca9dc1e1a56e0d4039d092c698c7834",
    "round61/Durations.csv": "4fcbdc93608c1e1350706c4471392641f21f0c39c19f6c29f2a33081f2d87fbc",
}
END = datetime(2026, 12, 1)
H = timedelta(hours=1)
START = D(8)
FEE = D("0.001")
KEYS = [(w, f, m) for w in ("full", "restart")
        for f in ("kucoin", "binance") for m in (0, 200)]


def require(ok, context):
    if not ok:
        raise ValueError(context)


def read(name):
    raw = (IDEAS / name).read_bytes()
    require(hashlib.sha256(raw).hexdigest() == PIN[name], "Changed input " + name)
    rows = defaultdict(list)
    for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
        if row.get("hours", "72") == "72":
            rows[row["window"], row["feed"], int(row["micro"])].append(row)
    require(set(rows) == set(KEYS), name)
    return rows


def timestamp(value):
    return datetime.fromisoformat(value.removesuffix("Z"))


def money(x):
    return format(x.normalize(), "f")


def check_case(key, accounts, decisions, sales, independent, durations):
    window, feed, micro = key
    account, = accounts
    original, = durations
    require(original["strategy"] == "PIP-426", key)
    require(not account["problem"] and all(D(account[k]) == 0 for k in
            ("missing", "unresolved", "outstanding_debit")), (key, "unsettled"))
    start = datetime(2025 if window == "full" else 2026, 8, 1)
    require(len(decisions) == (END - start).days * 4, (key, "calendar"))
    counts = Counter()
    last_exit = start - H
    sold = iter(sales)
    for offset, record in enumerate(decisions):
        t = start + offset * 6 * H
        require(timestamp(record["decision"]) == t, (key, t))
        label = record["status"]
        counts[label] += 1
        if not record["symbol"]:
            require(label == "blank", (key, t, label))
        elif t <= last_exit:
            require(label == "busy", (key, t, label))
        elif t + 73 * H >= END:
            require(label == "late", (key, t, label))
        else:
            require(label in {"close", "open", "bought"}, (key, t, label))
        if label != "bought":
            continue
        trade = next(sold)
        require(all(trade[k] == record[k] for k in ("symbol", "decision")), (key, t))
        entry, last_exit = map(timestamp, (trade["entry"], trade["exit"]))
        require(entry == t + H and entry <= last_exit < END, (key, t, "time"))
        require((trade["reason"] == "time" and last_exit == entry + 72 * H)
                or (trade["reason"] == "stop" and last_exit < entry + 72 * H),
                (key, t, "exit"))
    require(next(sold, None) is None and counts["bought"] == len(sales), key)
    require(all(counts[k] == int(account["refused_" + k]) for k in ("close", "open")), key)
    fixed_side = D(micro).scaleb(-6)
    cash = rebated = ceiling = START
    debit = credit = commission = fixed = price = gross = D(0)
    stops = 0
    for s, c in zip(sales, independent, strict=True):
        context = key, s["decision"]
        for k in s:
            if k in {"units", "buy", "sell", "debit", "credit", "net", "gross", "settled", "cap"}:
                require(D(s[k]) == D(c[k]), (context, k))
            else:
                require(s[k] == c[k], (context, k))
        q, buy, sell, paid, received, net, raw, cap = (
            D(s[k]) for k in ("units", "buy", "sell", "debit", "credit", "net", "gross", "cap"))
        principal, proceeds = q * buy, q * sell
        require(q > 0 and buy > 0 and sell > 0 and principal >= D("0.42"), context)
        require(cap == min(D("0.62"), cash / 10) and paid <= cap <= cash, context)
        require(paid == principal * (1 + FEE) + fixed_side, (context, "buy"))
        require(received == proceeds * (1 - FEE) - fixed_side, (context, "sell"))
        require(received - paid == net, (context, "net"))
        booked = (principal + proceeds) * FEE
        explicit = booked + fixed_side * 2
        effect = raw - (proceeds - principal)
        require(effect >= 0 and raw - net == explicit + effect, (context, "costs"))
        cash = cash - paid + received
        rebated = rebated - paid + received + explicit
        ceiling += raw
        debit += paid
        credit += received
        gross += raw
        price += effect
        fixed += fixed_side * 2
        commission += booked
        stops += s["reason"] == "stop"
        require(cash == D(s["settled"]) and rebated == cash + commission + fixed
                and ceiling == rebated + price, (context, "settlement"))
    explicit = commission + fixed
    cost = price + explicit
    totals = dict(sales=len(sales), stops=stops, cash=cash, gross=gross, cost=cost)
    require(all(D(account[k]) == v for k, v in totals.items()), (key, "PIP-426"))
    require(cash == D(account["remaining_cash"]) == START + credit - debit, key)
    compare = dict(totals, debit=debit, net=cash - START, fixed=fixed, other_cost=cost - fixed)
    require(all(D(original[k]) == v for k, v in compare.items()), (key, "PIP-433"))
    amounts = dict(cash=cash, fixed=fixed, commission=commission, explicit=explicit,
                   explicit_cash=rebated, price_effect=price, cost=cost, gross=gross,
                   gross_cash=ceiling, debit=debit, credit=credit)
    return dict(window=window, feed=feed, micro=micro, hours=72, sales=len(sales), stops=stops,
                **{k: money(v) for k, v in amounts.items()}), counts


def reject_mutations(tables):
    """Inject changes in memory after reading the pinned raw files."""
    key = ("restart", "binance", 200)
    tests = [
        ((2, 3), "credit", "0.01"),
        ((2, 3), "units", "1"),
        ((2, 3), "exit", "2026-12-01T00:00Z"),
        ((2,), "symbol", "wrong"),
        ((0,), "outstanding_debit", "0.001"),
        ((4,), "cost", "0.00"),
        ((1,), "status", "bought"),
        ((2,), None, None),
    ]
    for indices, field, replacement in tests:
        args = [table[key] for table in tables]
        for index in indices:
            rows = args[index]
            args[index] = [dict(rows[0], **{field: replacement}), *rows[1:]] if field else rows[:-1]
        try:
            check_case(key, *args)
        except (ValueError, StopIteration):
            continue
        raise ValueError(("accepted changed ledger", indices, field))
    return len(tests)


def build():
    tables = [read(k) for k in PIN]
    cases, counts = [], Counter()
    with localcontext() as ctx:
        ctx.prec = 50
        ctx.traps[Inexact] = True
        for key in KEYS:
            case, statuses = check_case(key, *(table[key] for table in tables))
            cases.append(case)
            counts.update(statuses)
        rejected = reject_mutations(tables)
    require(counts == dict(blank=6600, busy=1808, late=28, close=884, open=4, bought=420),
            "Unexpected review totals")
    require(sum(c["stops"] for c in cases) == 26, "Unexpected stops")
    repeats = 0
    for w, f, m in KEYS:
        if w == "restart":
            full = {s["decision"]: s for s in tables[2]["full", f, m]}
            for s in tables[2][w, f, m]:
                prior = full[s["decision"]]
                require(all(s[k] == prior[k] for k in s if k not in {"window", "settled"}),
                        ("changed restart sale", s["decision"]))
                repeats += 1
    require(repeats == 60, "Unexpected restart row count")
    return dict(hours=72, reviews=dict(counts), missing=0, unresolved=0,
                repeated_restart_rows=repeats, rejected_mutations=rejected, cases=cases)


if __name__ == "__main__":
    recalculated = json.dumps(build(), indent=2) + "\n"
    if sys.argv[1:] == ["--print"]:
        print(recalculated, end="")
    else:
        require(not sys.argv[1:], "Use no arguments to verify, or --print to emit JSON")
        require((HERE / "Result.json").read_text(encoding="utf-8") == recalculated, "Result drift")
        print("72h verified: 8 histories, 9,744 reviews, 420 sales including 60 restart repeats.")
