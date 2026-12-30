"""PIP-442. Reconcile the fixed 48-hour PIP-433 sales without opening price archives."""
import csv
import hashlib
import io
import json
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D, Inexact, localcontext
from fractions import Fraction
from pathlib import Path

HOME = Path(__file__).resolve().parent
SOURCE = HOME.parents[2] / "progress50/ideas/round61"
PINS = {
    "Sales.csv": "fa94f2bb44895c41ae89214f1019a759713cdbb3e629c1076462967cc55fd170",
    "critic/Sales.csv": "7838006b150b4c04de29a1bf394fdb25118fdc10e78f691ad4d56b4ed9ec7817",
    "Accounts.csv": "995cadb7e032cb1edbca475b1c891cec06f9dd805622ab1fa26b66f2bec57fc3",
    "Durations.csv": "4fcbdc93608c1e1350706c4471392641f21f0c39c19f6c29f2a33081f2d87fbc",
    "Reviews.csv": "959bb90c7ff90b5f62aff937bd8027c3c0131fd76d44e625a9d0ea1a58bb3527",
}
KEYS = [(w, f, m) for w in ("full", "restart") for f in ("kucoin", "binance") for m in (0, 200)]
H = timedelta(hours=1)
END = datetime(2026, 12, 1, tzinfo=UTC)
NUMERIC = "units buy sell debit credit net gross settled cap".split()


def require(test, why):
    if not test:
        raise ValueError(why)


def read(name):
    raw = (SOURCE / name).read_bytes()
    require(hashlib.sha256(raw).hexdigest() == PINS[name], "Changed source " + name)
    groups = defaultdict(list)
    for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
        if name == "Durations.csv" and row["hours"] != "48":
            continue
        k = row["window"], row["feed"], int(row["micro"])
        groups[k].append(row)
    require(set(groups) == set(KEYS), name + " coverage")
    return groups


def normalized(sale):
    return {c: D(x) if c in NUMERIC else x for c, x in sale.items()}


def signature(sale):
    return tuple(sale[c] for c in "decision symbol entry exit reason units buy sell debit credit net gross".split())


def independent_checks(books, files):
    # Do not credit fees on the excluded sales. Match the original exclusion first.
    for k, expected in {
        ("full", "kucoin", 0): ("7.995309824", "8.050247502"),
        ("full", "kucoin", 200): ("7.995266568", "8.05019414"),
        ("full", "binance", 0): ("7.831388305", "7.8837596585"),
        ("full", "binance", 200): ("7.831452493", "7.8838150485"),
    }.items():
        retained = [s for s in books[k] if s["symbol"] != "ZEC"]
        reference, = files["Durations.csv"][k]
        require(reference["top"] == "ZEC" and 8 + sum(Fraction(s["net"]) for s in retained)
                == Fraction(reference["no_asset"]), (k, "exclusion"))
        refund = 8 + sum(Fraction(s["units"]) * (Fraction(s["sell"]) - Fraction(s["buy"])) for s in retained)
        ceiling = 8 + sum(Fraction(s["gross"]) for s in retained)
        require((refund, ceiling) == tuple(map(Fraction, expected)), (k, "retained rows"))

    k = KEYS[0]
    first, *rest = books[k]
    for field, value in (("debit", first["debit"] + D("1e-12")),
                         ("settled", first["settled"] - D("1e-12")),
                         ("gross", first["gross"] + D("1e-12")),
                         ("exit", first["entry"]), ("units", first["units"] - D(".00001"))):
        altered = [dict(first, **{field: value}), *rest]
        try:
            check_case(k, altered, files["Reviews.csv"][k], files["Accounts.csv"][k][0],
                       files["Durations.csv"][k][0])
        except ValueError:
            continue
        raise ValueError("Accepted changed " + field)


def check_case(key, sales, reviews, account, target):
    window, feed, micro = key
    start = datetime(2025 if window == "full" else 2026, 8, 1, tzinfo=UTC)
    fee = D(micro) / 1_000_000
    require(target["strategy"] == "PIP-433", key)
    require(not account["problem"] and all(D(account[c]) == 0 for c in
            ("missing", "unresolved", "refused_open", "outstanding_debit")), (key, "incomplete"))
    require(len(reviews) == (END - start).days * 4, (key, "review count"))
    counts = Counter(row["status"] for row in reviews)
    require(counts["close"] == int(account["refused_close"]), (key, "refusals"))
    cash = explicit_cash = gross_cash = D(8)
    debit = credit = commission = fixed = price_effect = gross = D(0)
    sold = stops = 0
    last_exit = start - H
    for i, review in enumerate(reviews):
        decision = start + i * 6 * H
        issue = (key, review["decision"])
        require(datetime.fromisoformat(review["decision"]) == decision, (issue, "calendar"))
        status = review["status"]
        if not review["symbol"]:
            require(status == "blank", issue)
        elif decision <= last_exit:
            require(status == "busy", issue)
        elif decision + 49 * H >= END:
            require(status == "late", issue)
        else:
            require(status in ("close", "bought"), issue)
        if status != "bought":
            continue
        r = sales[sold]
        sold += 1
        require((review["decision"], review["symbol"]) == (r["decision"], r["symbol"]), issue)
        entry, last_exit = (datetime.fromisoformat(r[c]) for c in ("entry", "exit"))
        require(entry == decision + H and entry <= last_exit < END, (issue, "chronology"))
        if r["reason"] == "stop":
            stops += 1
            require(last_exit < entry + 48 * H, (issue, "stop"))
        else:
            require(r["reason"] == "time" and last_exit == entry + 48 * H, (issue, "time"))
        buy = r["units"] * r["buy"]
        sell = r["units"] * r["sell"]
        require(r["units"] > 0 and D(".42") <= buy < r["debit"] <= r["cap"]
                == min(D(".62"), cash / 10) and r["credit"] > 0, (issue, "size"))
        require(r["debit"] == buy * D("1.001") + fee, (issue, "debit"))
        require(r["credit"] == sell * D(".999") - fee, (issue, "credit"))
        require(r["net"] == r["credit"] - r["debit"], (issue, "net"))
        charged = (sell + buy) * D(".001")
        adverse_ticks = r["gross"] - (sell - buy)
        require(adverse_ticks >= 0 and r["net"] + charged + 2 * fee == sell - buy, (issue, "costs"))
        debit += r["debit"]
        credit += r["credit"]
        cash += r["net"]
        explicit_cash += sell - buy
        gross_cash += r["gross"]
        fixed += 2 * fee
        commission += charged
        price_effect += adverse_ticks
        gross += r["gross"]
        require(cash == r["settled"] == 8 + credit - debit, (issue, "settlement"))
        require(cash + commission + fixed == explicit_cash == gross_cash - price_effect,
                (issue, "running reconciliation"))
    require(sold == len(sales) == counts["bought"], (key, "unmatched sale"))
    explicit = commission + fixed
    cost = explicit + price_effect
    require(cash + cost == gross_cash == 8 + gross, (key, "end balance"))
    values = dict(sales=sold, stops=stops, debit=debit, fixed=fixed, net=credit - debit,
                  gross=gross, cash=cash, other_cost=cost - fixed, cost=cost)
    for col, expected in values.items():
        require(D(target[col]) == expected, (key, "Durations", col))
        if col in account:
            require(D(account[col]) == expected, (key, "Accounts", col))
    require(D(account["remaining_cash"]) == cash, (key, "remaining cash"))
    return dict(window=window, feed=feed, micro=micro, hours=48, sales=sold, stops=stops,
                cash=cash, fixed=fixed, commission=commission, explicit=explicit, explicit_cash=explicit_cash,
                price_effect=price_effect, cost=cost, gross=gross, gross_cash=gross_cash), counts


def compute():
    with localcontext() as ctx:
        ctx.prec = 50
        ctx.traps[Inexact] = True
        files = {name: read(name) for name in PINS}
        cases, counts, books = [], Counter(), {}
        repeated = changed_qty = 0
        for key in KEYS:
            rows = [normalized(s) for s in files["Sales.csv"][key]]
            require(rows == [normalized(s) for s in files["critic/Sales.csv"][key]], (key, "second ledger"))
            account, = files["Accounts.csv"][key]
            target, = files["Durations.csv"][key]
            case, statuses = check_case(key, rows, files["Reviews.csv"][key], account, target)
            cases.append(case)
            counts.update(statuses)
            w, f, m = key
            books[key] = rows
            if w == "restart":
                original = {signature(s) for s in books["full", f, m]}
                require(all(signature(s) in original for s in rows), (key, "restart membership"))
                repeated += len(rows)
            if m:
                for a, b in zip(books[w, f, 0], rows, strict=True):
                    require(signature(a)[:5] == signature(b)[:5], (key, "charge schedules"))
                    changed_qty += a["units"] != b["units"]
        require(counts == dict(blank=6600, busy=1622, late=28, close=968, bought=526)
                and repeated == 78, "PIP-433 review reconciliation")
        independent_checks(books, files)
        record = dict(source="PIP-433", checks=dict(reviews=dict(counts), second_ledger_matches=counts["bought"],
                      restart_repeats=repeated, changed_quantity_pairs=changed_qty,
                      missing=0, unresolved=0, outstanding_debit="0"), cases=cases)
        return json.loads(json.dumps(record, default=lambda d: format(d.normalize(), "f")))


if __name__ == "__main__":
    require(sys.version_info[:2] == (3, 12), "Use Python 3.12")
    result = compute()
    require(result == json.loads((HOME / "Result.json").read_text(encoding="utf-8")), "Result.json mismatch")
    print("PIP-442 48 h OK. Eight histories, 526 matching sales, 78 restart repeats and 9,744 reviews.")
