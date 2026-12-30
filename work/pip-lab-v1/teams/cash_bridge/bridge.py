"""PIP-281. Reprice the cost of prefunding a month's bills in the checked local archive."""
from collections import Counter
import csv
import datetime as dt
import hashlib
import importlib.util
import io
import itertools
import json
from math import floor, fsum, isfinite
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PRIOR = HERE.parent / "creative_contributions"
PIN = HERE / "Seal.json"
START = 40_000
BILL = 400_000  # cents
TOL = .00001
METHODS = ("blend", "leader", "spy", "qqq", "cash", "blend_no_spy")
COSTS = ("standard", "stress")
POLICIES = ("original", "sale_only", "gap", "bridge")
SHOCKS = ("steady", "first", "consecutive", "bookends")
BLOCKS = ("best", "spending", "saving")
KEY = ("start", "strategy", "cost", "contribution", "policy", "shock", "omit")


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def readjson(path):
    return json.loads(path.read_bytes())


def payload(data):
    return (json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def put(name, raw):
    path = HERE / name
    check(path == path.resolve() and path.parent == HERE, "output path")
    if not path.exists():
        with path.open("xb") as f:
            f.write(raw)
    digest = sha(path)
    check(digest == hashlib.sha256(raw).hexdigest(), "saved output changed " + name)
    return digest


def putcsv(name, records):
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=records[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    return put(name, stream.getvalue().encode("ascii"))


def prior():
    spec = importlib.util.spec_from_file_location("cash_history", PRIOR / "study.py")
    p = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(p)
    return p


def guard():
    known = {
        PRIOR / "Seal.json": "11f6d0b899ef5a17bff847539d899f47df17973d52aa2c71b9b4b34642ffa0fc",
        PRIOR / "Summary.json": "529f731f177cfc0470cbacec4aedc4fe164a927a62e0ad018c824e149d660e9e",
        PRIOR / "independent/Agreement.json": "d99d6e5b5a9544c8e12535df5716bab1c02e8a998d22de45aa5f984101e9915d",
        HERE / "Plan.md": "4b458585e58d50ec55a586dc47e32f3672514d5ddd9ccd7dcabd3e362d9e3fe1",
    }
    for file, expected in known.items():
        check(sha(file) == expected, "input " + str(file))
    check(readjson(HERE / "Design.json")["plan_sha256"] == known[HERE / "Plan.md"], "design seal")
    historical = readjson(PRIOR / "Seal.json")["inputs"]
    for name, expected in historical.items():
        check(sha(ROOT / name) == expected, "changed sealed price or method " + name)
        known[ROOT / name] = expected
    status = readjson(PRIOR / "independent/Agreement.json")
    check(status["mismatches"] == 0, "prior arithmetic")
    for name in ("Accounts.csv", "Months.csv"):
        digest = readjson(PRIOR / "Summary.json")["files"][name]
        check(digest == sha(PRIOR / name) == status["files"][name], "archived result")
        known[PRIOR / name] = digest
    check(prior().inputs() == historical, "archived input receipt")
    for name in ("Design.json", "bridge.py"):
        known[HERE / name] = sha(HERE / name)
    return {f.relative_to(ROOT).as_posix(): digest for f, digest in known.items()}


def surplus(value, supplied):
    return max(0, floor((value - supplied) * 100 + 1e-7))


def matches(x, y):
    return abs(x - y) < TOL


def make_key(row):
    return tuple(row[k] for k in KEY)


def receivable(shock, n, length, amount):
    return 0 if n in {"steady": (), "first": (61,), "consecutive": (61, 62),
                      "bookends": (61, length)}[shock] else amount


def replay(market, params, block=()):
    engine, sessions, weights = market
    start, method, cost, monthly, policy, shock, omit = params
    label = dict(zip(KEY, params, strict=True))
    months = [m for m in sessions if m >= start]
    cashbook = engine.Balance(cost, "retain")
    reserve = policy in ("gap", "bridge")
    goal = BILL - 100 * monthly if policy == "gap" else BILL if reserve else 0
    principal = opening = START
    carry = pending = excess = 0
    peak = units = 1.0
    worst = below = 0.
    paid_so_far = earned_so_far = 0
    gains, rows = [], []
    for n, ym in enumerate(months, 1):
        spending = n > 60
        sweep = n == 59 and policy != "original"
        earned = receivable(shock, n, len(months), monthly)
        deposit = 0 if spending else earned
        income = earned - deposit
        prior_pending = pending
        released = prior_pending
        opening_carry = carry
        amount_due = BILL if spending else 0
        values = []
        marks = []
        first_breach = None
        cashbook.tally()
        only_cash = not cashbook.positions
        target = {} if ym in block else weights[method, ym]
        clock = sessions[ym]
        check(len(clock) > 15 and all(d[:7] == ym for d, _ in clock), "incomplete month")
        for j, (date, prices) in enumerate(clock):
            if j == 0:
                sold = cashbook.sell(prices, target)
                buy_at = 3 if sold or cashbook.delay else 0
                cashbook.delay = False
            if j == buy_at:
                cashbook.buy(prices, target)
            mark = cashbook.mark(prices)
            value = cashbook.cash + (1 - cashbook.rate) * mark - len(cashbook.positions) * cashbook.flat
            check(isfinite(value) and value > 0, "failed price")
            marks.append(mark)
            values.append(value)
            rebased = units * (value / opening)
            peak = max(peak, rebased)
            worst = max(worst, 1 - rebased / peak)
            below = max(below, principal - value)
            if first_breach is None and value < principal - TOL:
                first_breach = date
        if spending or sweep:
            cashbook.delay = bool(cashbook.sell(prices, {}))
            check(not cashbook.positions and matches(value, cashbook.cash), "exit reconciliation")
            value = cashbook.cash
        delta = value - opening
        if only_cash and not cashbook.buys:
            check(delta == 0, "cash gained")
        gains.append(delta)
        units *= value / opening
        available = carry + released + income * 100
        paid = min(amount_due, available)
        remaining = available - paid
        if reserve:
            carry = remaining
        else:
            check(opening_carry == 0, "baseline carry")
            excess += remaining
        if sweep and reserve:
            request = goal
        elif spending:
            request = max(0, goal - carry) if reserve else BILL - 100 * income
        else:
            request = 0
        pending = min(request, surplus(value, principal))
        cashbook.cash += deposit - pending / 100
        principal += deposit
        closing = cashbook.net_if_closed(prices)
        check(cashbook.cash > -TOL and closing > 0, "overdraft")
        check(pending == 0 or closing >= principal - TOL, "distributed principal")
        check(not pending or spending or (sweep and reserve), "early payment")
        check(matches(closing + pending / 100 - opening - deposit, delta), "portfolio identity")
        paid_so_far += paid
        earned_so_far += earned
        assets = closing + (pending + carry + excess) / 100
        check(matches(START + earned_so_far + fsum(gains), assets + paid_so_far / 100), "household identity")
        check(0 <= carry <= goal and (excess == 0 or not reserve), "unassigned reserve")
        check(income == 0 or deposit == 0, "double counted income")
        check(not spending or paid <= opening_carry + prior_pending + income * 100, "early release")
        check(not (n == 61 and released), "unexpected advance")
        rows.append(dict(**label, n=n, month=ym, opening=opening, closing=closing, supplied=principal,
                         gain=delta, rolling_12=fsum(gains[-12:]) if n >= 12 else None,
                         earned=earned, deposit=deposit, income=income,
                         requested=request / 100, allocated=pending / 100, released=released / 100,
                         release_day=clock[3][0] if released else None, carry_open=opening_carry / 100,
                         carry=carry / 100, excess=excess / 100, pending=pending / 100,
                         deadline=clock[-1][0] if spending else None,
                         bill=amount_due / 100, paid=paid / 100, gap=(amount_due - paid) / 100,
                         household_assets=assets, fees=cashbook.fees, buys=cashbook.buys,
                         sales=cashbook.sales, full_sales=cashbook.closures, turnover=cashbook.turnover,
                         exposure=fsum(marks) / len(clock), sessions=len(clock), invested_days=sum(v > 0 for v in marks),
                         buy_session=clock[buy_at][0] if cashbook.buys else None, drawdown=worst,
                         low=min(values), high=max(values), max_below=below, first_breach=first_breach))
        opening = closing
    check(not cashbook.positions and matches(opening, cashbook.cash), "unsettled book")
    return summarize(label, rows, goal, block), rows


def summarize(label, rows, goal, block):
    save, spend = rows[:60], rows[60:]
    finish = rows[-1]
    sw = save[-1]

    def total(field, sub=rows):
        return fsum(r[field] for r in sub)

    def mean_exposure(sub):
        return fsum(r["sessions"] * r["exposure"] for r in sub) / total("sessions", sub)

    bad = [r for r in spend if r["gap"] > 0]
    rolled = [r for r in rows if r["rolling_12"] is not None]
    poorest = min(rows, key=lambda r: r["gain"])
    first_breach = next((r["first_breach"] for r in spend if r["first_breach"]), None)
    wealth = finish["household_assets"] - sw["household_assets"]
    net_pay = total("paid") - total("income")
    phase_gain = total("gain", spend)
    stocked = finish["carry"] + finish["pending"]
    total_gap = total("gap")
    check(matches(wealth, phase_gain - net_pay), "switch to end accounting")
    check(matches(total("paid") + total_gap, len(spend) * 4000), "bill totals")
    check(matches(total("released") + finish["pending"], total("allocated")), "pending proceeds")
    check(matches(total("gain") + finish["supplied"], finish["closing"] + total("allocated")), "treasury")
    check(total("earned") == total("deposit") + total("income"), "earnings")
    if label["strategy"] == "cash":
        check(total("gain") == total("fees") == total("allocated") == finish["drawdown"] == 0, "cash control")
    return dict(**label, omit_from=block[0] if block else None, omit_to=block[-1] if block else None,
                months=len(rows), spend_months=len(spend), end=finish["month"], supplied=finish["supplied"],
                earned=total("earned"), deposits=total("deposit"), income=total("income"),
                gain=total("gain"), average_gain=total("gain") / len(rows), first_12_gain=total("gain", rows[:12]),
                first_16_gain=total("gain", rows[:16]), after_12_gain=total("gain", rows[12:]),
                saving_gain=total("gain", save), phase_gain=phase_gain,
                phase_12_gain=total("gain", spend[:12]) if len(spend) >= 12 else None,
                phase_later_gain=total("gain", spend[12:]) if len(spend) > 12 else None,
                last_gain=finish["gain"], winning_4k=sum(r["gain"] >= 4000 for r in rows),
                losses=sum(r["gain"] < 0 for r in rows), phase_losses=sum(r["gain"] < 0 for r in spend),
                worst_month=poorest["month"], worst_gain=poorest["gain"],
                best_year=max(r["rolling_12"] for r in rolled), worst_year=min(r["rolling_12"] for r in rolled),
                drawdown=finish["drawdown"], max_below=finish["max_below"],
                phase_first_breach=first_breach, phase_max_below=max(0., finish["supplied"] - min(r["low"] for r in spend)),
                exposed=mean_exposure(rows), phase_exposed=mean_exposure(spend), month60_exposed=sw["exposure"],
                bills=total("bill"), paid=total("paid"), gap=total_gap, full=len(spend) - len(bad),
                first_miss=bad[0]["month"] if bad else None, last_miss=bad[-1]["month"] if bad else None,
                misses=" ".join(r["month"] for r in bad),
                phase_current=sum(r["gain"] + r["income"] >= 4000 for r in spend),
                first_bill=spend[0]["paid"], last_bill=finish["paid"], target_reserve=goal / 100,
                prefunded=save[-2]["allocated"], switch_portfolio=sw["closing"], switch_cash=sw["carry"],
                switch_wealth=sw["household_assets"], final_cash=finish["closing"], carry=finish["carry"],
                pending=finish["pending"], excess=finish["excess"], restocked=stocked,
                final_wealth=finish["household_assets"], wealth_change=wealth,
                previous_wealth_used=max(0., -wealth), portfolio_paid=net_pay,
                allocated=total("allocated"), phase_allocated=total("allocated", spend),
                released=total("released"), phase_released=total("released", spend),
                principal_short=max(0., finish["supplied"] - finish["closing"]),
                principal_ok=finish["closing"] >= finish["supplied"] - TOL, wealth_ok=wealth >= -TOL,
                bills_ok=not bad, reserve_ok=stocked >= 4000,
                fees=total("fees"), phase_fees=total("fees", spend), turnover=total("turnover"),
                buys=int(total("buys")), sales=int(total("sales")), full_sales=int(total("full_sales")),
                invested_days=int(total("invested_days")))


def strongest(rows, name):
    relevant = rows if name == "best" else rows[60:] if name == "spending" else rows[:60]
    index = max(range(11, len(relevant)), key=lambda j: relevant[j]["rolling_12"])
    return [r["month"] for r in relevant[index - 11:index + 1]]


def validate_prior(ledgers, accounts):
    bp = prior()
    def historical_key(row):
        return (row["start"], row["strategy"], row["cost"], int(row["contribution"]),
                "original", "steady", "none")
    legacy_months = legacy_accounts = fields = 0
    largest = 0.
    for filename, columns in (
        ("Months.csv", "opening closing supplied gain earned deposit allocated released fees turnover buys sales full_sales drawdown"),
        ("Accounts.csv", "gain supplied final_cash first_12_gain first_16_gain after_12_gain worst_gain fees turnover buys sales full_sales allocated released pending drawdown"),
    ):
        for old in bp.table(PRIOR / filename):
            key = historical_key(old)
            if old["mode"] != "hybrid" or key not in ledgers:
                continue
            if filename == "Months.csv":
                row = ledgers[key][int(old["n"]) - 1]
                legacy_months += 1
                check(row["month"] == old["month"] and (row["release_day"] or "") == old["release_day"], "calendar")
                extra = {"paid": "mix_available", "income": "external_spent", "gap": "gap_available"}
            else:
                row = accounts[key]
                legacy_accounts += 1
                extra = {"full": "full_available", "phase_gain": "spending_phase_gain", "gap": "available_shortfall"}
            for new, prev in (dict(zip(columns.split(), columns.split(), strict=True)) | extra).items():
                diff = abs(float(old[prev]) - row[new])
                fields += 1
                largest = max(largest, diff)
                check(diff < TOL, (filename, key, new, diff))
    check(legacy_accounts == 50 and legacy_months == 4740, ("historical match count", legacy_months, legacy_accounts))
    return dict(months=legacy_months, accounts=legacy_accounts, numeric_fields=fields, largest_difference=largest)


def comparisons(books, ledgers):
    output = []
    for key, rec in books.items():
        if rec["policy"] != "bridge":
            continue
        def variant(name):
            return key[:4] + (name,) + key[5:]
        for other in ("original", "sale_only", "gap"):
            v = variant(other)
            if v not in books:
                continue
            ref = books[v]
            for left, right in zip(ledgers[key][:58], ledgers[v][:58], strict=True):
                check(all(left[f] == right[f] for f in left if f != "policy"), "premature reserve change")
            if other == "sale_only":
                check(ledgers[key][58]["fees"] == ledgers[v][58]["fees"], "sweep trading changed")
                check(matches(ledgers[v][58]["closing"] - ledgers[key][58]["closing"], rec["prefunded"]), "funding")
            changes = {field: rec[field] - ref[field] for field in
                       ("gain", "saving_gain", "phase_gain", "fees", "phase_fees", "turnover", "exposed",
                        "phase_exposed", "month60_exposed", "full", "paid", "gap", "final_cash", "final_wealth",
                        "pending", "carry", "excess", "wealth_change")}
            check(matches(changes["gain"], changes["paid"] + changes["final_wealth"]), "paired wealth")
            output.append(dict(**dict(zip(KEY, key, strict=True)), compared_to=other, **changes,
                               gross_change=changes["gain"] + changes["fees"]))
    return output


def run():
    check(readjson(PIN)["inputs"] == guard(), "seal")
    engine, sessions, weights, _ = prior().market()
    for ym in sessions:
        if ym >= "2017-01":
            for method in ("blend", "leader"):
                check(weights[method, ym].get("QQQ", 0) == 0, "direct QQQ")
            weights["blend_no_spy", ym] = {s: w for s, w in weights["blend", ym].items() if s != "SPY"}
    market = (engine, sessions, weights)
    books, ledgers = {}, {}
    def add(params, block=()):
        check(params not in books, "duplicate account")
        books[params], ledgers[params] = replay(market, params, block)
    for yr in range(2017, 2022):
        start = str(yr) + "-01"
        for method, cost, contribution, policy in itertools.product(METHODS, COSTS, (1000, 2000), POLICIES):
            for shock in (SHOCKS if yr in (2017, 2021) else ("steady",)):
                add((start, method, cost, contribution, policy, shock, "none"))
    for method, cost, policy in itertools.product(METHODS, COSTS, POLICIES):
        add(("2017-01", method, cost, 0, policy, "steady", "none"))
    for method, contribution, blockname in itertools.product(METHODS, (1000, 2000), BLOCKS):
        prior_key = ("2017-01", method, "standard", contribution, "original", "steady", "none")
        selected = strongest(ledgers[prior_key], blockname)
        check(len(selected) == 12, "block")
        for cost, policy in itertools.product(COSTS, ("original", "bridge")):
            add(("2017-01", method, cost, contribution, policy, "steady", blockname), selected)
    check(len(books) == 1248, "account count")
    validation = validate_prior(ledgers, books)
    deltas = comparisons(books, ledgers)
    for key, rec in books.items():
        if rec["strategy"] == "cash" and rec["omit"] != "none":
            no_omit = books[key[:-1] + ("none",)]
            check(all(rec[f] == no_omit[f] for f in rec if not f.startswith("omit")), "omitted cash changed")
    monthly = [r for batch in ledgers.values() for r in batch]
    check(len(monthly) == 116928, "row count")
    files = {name: putcsv(name, rows) for name, rows in (
        ("Accounts.csv", list(books.values())), ("Months.csv", monthly), ("Changes.csv", deltas))}
    def select(account):
        return (account["start"] == "2017-01" and account["contribution"] > 0 and
                account["policy"] == "bridge" and account["omit"] == "none" and account["shock"] == "steady")
    choices = [r for r in books.values() if select(r)]
    audit = dict(task="PIP-281", status="retrospective, shared paths, no independently observed future",
                 seal=sha(PIN), files=files, accounts=len(books), account_months=len(monthly),
                 common_months=len({r["month"] for r in monthly}),
                 sessions=sum(len(days) for m, days in sessions.items() if m >= "2017-01"),
                 excluded_partial=["2026-07"], missing_prices=0, unmatched_closures=0, actual_orders=0,
                 direct_QQQ_blend_leader=0, original_agreement=validation, alternatives_compared=len(deltas),
                 strategy_counts=Counter(r["strategy"] for r in books.values()),
                 first_year_48k=sum(r["first_12_gain"] >= 48000 for r in books.values()),
                 conditions="USD. Whole principal protected at allocation, no protection against price fluctuations. No FX, personal investment taxes or transfer costs.",
                 primary=choices)
    print("Summary", put("Summary.json", payload(audit)), validation, len(books), len(monthly))


if __name__ == "__main__":
    check(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, "Python 3.12 -B")
    if sys.argv[1:] == ["seal"]:
        check(not PIN.exists(), "sealed")
        print(put("Seal.json", payload(dict(inputs=guard(), utc=dt.datetime.now(dt.timezone.utc).isoformat()))))
    else:
        check(not sys.argv[1:], "unknown option")
        run()
