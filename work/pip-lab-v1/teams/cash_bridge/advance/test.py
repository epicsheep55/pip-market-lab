"""PIP-281 post-result check. Shift sale dates while respecting the four-session delay."""
import csv
import datetime
from decimal import Decimal as D, getcontext
import hashlib
import io
import json
from math import fsum
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
MAIN = HERE.parent
sys.path.insert(0, str(MAIN))
import bridge as main

getcontext().prec = 36
check = main.check
sha = main.sha
TOL = main.TOL
PIN = HERE / "Seal.json"
RULES = ("month_end", "opening", "exit_only", "expected", "full")
KEY = ("start", "strategy", "cost", "contribution", "shock", "omit")


def write(name, data):
    if isinstance(data, list):
        out = io.StringIO()
        dest = csv.DictWriter(out, fieldnames=data[0], lineterminator="\n")
        dest.writeheader()
        dest.writerows(data)
        buf = out.getvalue().encode("ascii")
    else:
        buf = main.payload(data)
    path = HERE / name
    check(path == path.resolve() and path.parent == HERE, "target")
    if not path.exists():
        with path.open("xb") as f:
            f.write(buf)
    check(sha(path) == hashlib.sha256(buf).hexdigest(), "changed file " + name)
    return sha(path)


def inputs():
    fixed = {
        HERE / "Plan.md": "56a8a24e9536ddd7163399b40a6026de3415c381c3f2ec2a6118e9a7d4ea21f9",
        MAIN / "Seal.json": "29b2dd80d0294f73e0ae20957ddcdc44f8c732ce41381215170eb415dcff2a2d",
        MAIN / "Summary.json": "1ec48422e7c7d0d7b3c87081b8e3745119604f1f644e76fec373ca9544ae67b4",
        MAIN / "timing/Cases.csv": "b673a23685094320029fc3d7d0cb6d014e2ca7920d2607c75e701b5a169fe28a",
        HERE / "test.py": sha(HERE / "test.py"),
    }
    for file, digest in main.readjson(MAIN / "Summary.json")["files"].items():
        fixed[MAIN / file] = digest
    for file, digest in fixed.items():
        check(sha(file) == digest, "source " + str(file))
    check(main.readjson(MAIN / "Seal.json")["inputs"] == main.guard(), "main receipt")
    return {p.relative_to(MAIN).as_posix(): v for p, v in fixed.items()}


def records(name):
    with (MAIN / name).open(newline="", encoding="ascii") as f:
        yield from csv.DictReader(f)


def index(row):
    return tuple(row[k] for k in KEY)


def load():
    def eligible(row):
        return (row["start"] in ("2017-01", "2021-01") and row["policy"] == "bridge" and
                row["contribution"] != "0")
    accounts = {index(r): r for r in records("Accounts.csv") if eligible(r)}
    batches = {k: [] for k in accounts}
    for r in records("Months.csv"):
        if eligible(r) and int(r["n"]) >= 59:
            batches[index(r)].append(r)
    checks = {}
    for r in records("timing/Cases.csv"):
        if r["deadline"] != "opening" or r["refill"] != "4000" or r["contribution"] == "0":
            continue
        first = "2022-01" if r["start"] == "2017-01" else "2026-01"
        if r["first_absent"] not in ("", first):
            continue
        k = tuple(r[c] for c in KEY[:4]) + (("steady", "first", "consecutive")[int(r["absent"])], "none")
        check(k not in checks, "duplicate opening")
        checks[k] = r
    check(len(accounts) == 264 and len(checks) == 144, "conditions")
    return accounts, batches, checks


def audit_market(state, clock, target, end, rate):
    # Independent dollar ledger. Holdings are marked in dollars, not units.
    cash, holdings, old, lagged = state
    target = {s: D(str(w)) for s, w in target.items()}
    start = {s: D(str(v)) for s, v in clock[0][1].items()}
    marked = {s: x * start[s] / old[s] for s, x in holdings.items()}
    total = cash + sum(marked.values())
    fees = D(0)
    sold = 0
    for s, size in list(marked.items()):
        wanted = total * target.get(s, D(0))
        if wanted and size - wanted < 25:
            continue
        fee = 1 + (size - wanted) * rate
        cash += size - wanted - fee
        fees += fee
        sold += 1
        if wanted:
            marked[s] = wanted
        else:
            del marked[s]
    trade = {s: D(str(v)) for s, v in clock[3 if lagged or sold else 0][1].items()}
    marked = {s: x * trade[s] / start[s] for s, x in marked.items()}
    total = cash + sum(marked.values())
    demand = {s: total * w - marked.get(s, 0) for s, w in target.items()}
    demand = {s: v for s, v in demand.items() if v >= 25}
    if demand:
        budget = (cash - len(demand)) / (1 + rate)
        factor = min(D(1), max(D(0), budget / sum(demand.values())))
        check(factor > 0, "analytical no cash")
        for s, v in demand.items():
            marked[s] = marked.get(s, 0) + v * factor
        gross = sum(demand.values()) * factor
        fees += len(demand) + gross * rate
        cash -= len(demand) + gross * (1 + rate)
    exit_prices = {s: D(str(v)) for s, v in clock[end][1].items()}
    marked = {s: x * exit_prices[s] / trade[s] for s, x in marked.items()}
    exit_fee = len(marked) + sum(marked.values()) * rate
    value = cash + sum(marked.values()) - exit_fee
    check(cash >= D("-1e-20") and value > 0, "dollar ledger")
    return value, fees, exit_fee, (cash, marked, exit_prices, False), len(demand), sold


def simulate(engine, sessions, weights, account, batch, rule, errors):
    key = {k: account[k] for k in KEY} | {"rule": rule}
    amount = int(account["contribution"])
    rate = D("0.0005") if account["cost"] == "standard" else D("0.002")
    book = engine.Balance(account["cost"], "retain")
    source = batch[0]
    check(source["n"] == "59" and batch[1]["n"] == "60", "savings")
    principal = int(account["supplied"])
    carry = int(round(float(source["allocated"]) * 100))
    pending = 0
    book.cash = float(source["closing"])
    # Month 59 sold all positions. The prior matched month 60 specifies its actual buy session.
    clock60 = sessions[batch[1]["month"]]
    book.delay = batch[1]["buy_session"] == clock60[3][0]
    analytic = (D(source["closing"]), {}, {}, book.delay)
    rows = []
    paid_total = income_total = 0
    switch = float(account["switch_wealth"])
    is_early = rule in ("full", "expected")
    opening_deadline = rule != "month_end"
    def match(a, b, kind):
        diff = abs(float(a) - float(b))
        check(diff < TOL, (key, kind, a, b))
        errors[kind][0] += 1
        errors[kind][1] = max(errors[kind][1], diff)
    for archived in batch[1:]:
        n = int(archived["n"])
        ym = archived["month"]
        clock = sessions[ym]
        last = len(clock) - 1
        early_sale = n > 60 and rule in ("exit_only", "full", "expected")
        sell_at = last - 4 if early_sale else last
        check(3 < sell_at, "sessions")
        target = weights[account["strategy"], ym]
        if account["omit"] != "none" and account["omit_from"] <= ym <= account["omit_to"]:
            target = {}
        before = carry
        paid = 0
        if n > 60 and opening_deadline:
            paid = min(400000, carry)
            carry -= paid
        prior_release = pending
        carry += prior_release
        starting = book.net_if_closed(sessions[batch[n - 60]["month"]][-1][1])
        book.tally()
        exposure = []
        for day, (_, price) in enumerate(clock[:sell_at + 1]):
            if day == 0:
                sold = book.sell(price, target)
                buy_at = 3 if sold or book.delay else 0
                book.delay = False
            if day == buy_at:
                book.buy(price, target)
            exposure.append(book.mark(price))
        value, afee, aexit, held, nbuys, sold = audit_market(analytic, clock, target, sell_at, rate)
        match(value, book.net_if_closed(price), "dollar_market")
        match(afee, book.fees, "dollar_market")
        check(nbuys == book.buys and sold == book.sales, "trades")
        if n == 60:
            book.cash += amount
            analytic = (held[0] + amount, *held[1:])
            match(book.net_if_closed(price), archived["closing"], "month60")
            match(book.fees, archived["fees"], "month60")
            match(carry / 100, archived["carry"], "month60")
            continue
        book.delay = bool(book.sell(price, {}))
        match(value, book.cash, "dollar_market")
        match(afee + aexit, book.fees, "dollar_market")
        delta = book.cash - starting
        cap = main.surplus(book.cash, principal)
        if is_early:
            # No access to the month's actual pay in this calculation.
            target_cents = 400000 - (100 * amount if rule == "expected" else 0)
            allocated = min(cap, max(0, target_cents - carry))
            carry += allocated
            pending = 0
            check(last - sell_at == 4 and not prior_release, "release schedule")
        income = int(archived["income"]) * 100
        carry += income
        if not opening_deadline:
            paid = min(400000, carry)
            carry -= paid
        if not is_early:
            allocated = min(cap, max(0, 400000 - carry))
            pending = allocated
        book.cash -= allocated / 100
        analytic = (value - D(allocated) / 100, {}, {}, bool(held[1]))
        match(analytic[0], book.cash, "dollar_market")
        check(allocated == 0 or book.cash >= principal - TOL, "spent principal")
        check(not opening_deadline or paid <= before, "paid late")
        check(0 <= carry <= 400000 + amount * 100, "unfunded carry")
        paid_total += paid
        income_total += income
        assets = book.cash + (pending + carry) / 100
        rows.append(dict(**key, n=n, month=ym, deadline=clock[0 if opening_deadline else -1][0],
                         sale_clock=clock[sell_at][0], release_prior=prior_release / 100,
                         previous_day=clock[3][0] if prior_release else None,
                         release_current=allocated / 100 if is_early else 0,
                         current_day=clock[-1][0] if allocated and is_early else None,
                         carry_open=before / 100, income=income / 100, paid=paid / 100, gap=(400000 - paid) / 100,
                         carry=carry / 100, allocated=allocated / 100, pending=pending / 100,
                         opening=starting, gain=delta, fees=book.fees, buys=book.buys, sales=book.sales,
                         exposure=fsum(exposure) / len(clock), sessions=len(clock), closing=book.cash, assets=assets))
        match(switch + income_total / 100 + fsum(r["gain"] for r in rows), assets + paid_total / 100, "wealth")
        if rule == "month_end":
            for field in ("paid", "gap", "allocated", "pending", "carry", "fees", "buys", "sales", "opening",
                          "gain", "closing", "exposure"):
                match(rows[-1][field], archived[field], "month_end")
        if key["strategy"] == "cash":
            check(delta == allocated == book.fees == 0, "cash")
    misses = [r for r in rows if r["gap"]]
    result = dict(**key, bills=len(rows), full=len(rows) - len(misses), gap=4000 * len(rows) - paid_total / 100,
                  first_miss=misses[0]["month"] if misses else None, first_paid=rows[0]["paid"],
                  second_paid=rows[1]["paid"], paid=paid_total / 100, income=income_total / 100,
                  opening_reserve=rows[0]["carry_open"], switch_wealth=switch,
                  gain=fsum(r["gain"] for r in rows), fees=fsum(r["fees"] for r in rows),
                  exposure=fsum(r["sessions"] * r["exposure"] for r in rows) / sum(r["sessions"] for r in rows),
                  closing=book.cash, principal=principal, principal_short=max(0, principal - book.cash),
                  carry=carry / 100, peak_carry=max(r["carry"] for r in rows), pending=pending / 100,
                  assets=assets, wealth_change=assets - switch, worst_gain=min(r["gain"] for r in rows),
                  losses=sum(r["gain"] < 0 for r in rows))
    return result, rows


def run():
    check(main.readjson(PIN)["inputs"] == inputs(), "changed seal")
    engine, sessions, weights, _ = main.prior().market()
    for ym in sessions:
        weights["blend_no_spy", ym] = {s: w for s, w in weights["blend", ym].items() if s != "SPY"}
    cases, ledgers, baselines = load()
    out, months, initials = [], [], {}
    errors = {name: [0, 0.] for name in ("month60", "dollar_market", "month_end", "opening", "wealth")}
    for key, acct in cases.items():
        for rule in RULES:
            result, rows = simulate(engine, sessions, weights, acct, ledgers[key], rule, errors)
            if key in baselines and rule == "opening":
                ref = baselines[key]
                for field, old in (("full","complete"), ("gap","gap"), ("paid","paid"), ("first_paid","first_paid"),
                                   ("second_paid","second_paid"), ("gain","gains_spending"), ("closing","portfolio"),
                                   ("assets","wealth"), ("pending","pending"), ("carry","carry")):
                    dif = abs(float(ref[old]) - result[field])
                    check(dif < TOL, (field, old, dif, key))
                    errors["opening"][0] += 1
                    errors["opening"][1] = max(errors["opening"][1], dif)
            if rule in ("expected", "full"):
                initials[key + (rule,)] = rows[0]["allocated"]
            out.append(result)
            months.extend(rows)
    tests = 0
    for key, amount in initials.items():
        if key[4] != "steady":
            check(initials[key[:4] + ("steady",) + key[5:]] == amount, "advance knowledge of interruption")
            tests += 1
    check(tests == 288 and len(out) == 1320 and errors["opening"][0] == 1440, "counts")
    files = {"Accounts.csv": write("Accounts.csv", out), "Months.csv": write("Months.csv", months)}
    headline = [r for r in out if r["start"] == "2017-01" and r["strategy"] == "blend"
                and r["omit"] == "none" and r["shock"] == "steady"]
    print(write("Summary.json", dict(seal=sha(PIN), files=files, checks_count_and_max_difference=errors,
                                    interruptions_checked_before_disclosure=tests, conditions=len(cases),
                                    accounts=len(out), spending_months=len(months), primary=headline,
                                    missing_prices=0, actual_orders=0, scope="post-result timing sensitivity only")))


if __name__ == "__main__":
    check(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, "Python 3.12 -B")
    if sys.argv[1:] == ["seal"]:
        check(not PIN.exists(), "sealed")
        print(write("Seal.json", dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(), inputs=inputs())))
    else:
        check(not sys.argv[1:], "unknown option")
        run()
