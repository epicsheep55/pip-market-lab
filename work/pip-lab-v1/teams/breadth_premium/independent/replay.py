"""PIP-249 second implementation. Run with Python 3.12 -B -I -S."""
from __future__ import annotations

import csv
import io
import json
import statistics
import sys
from collections import Counter
from datetime import date, datetime, timezone
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from archive import Book, DAY, HERE, D, digest, ensure

USD = 1_000_000
CENT = USD // 100
START = 40_000 * USD
PLAN = "c5924ac0f6544d178d1b5807bf97a1228f8a0807cc70a1cf95881b8ed08a65aa"
PERIODS = {"early": (date(2024, 2, 1), date(2025, 7, 31)),
           "later": (date(2025, 8, 1), date(2026, 11, 30))}


def bake(obj):
    return (json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=True) + "\n").encode("ascii")


def metadata():
    ensure(sys.version_info[:2] == (3, 12), "Python version")
    ensure(digest((HERE.parent / "Plan.md").read_bytes()) == PLAN, "changed study")
    return {name: digest((HERE / name).read_bytes())
            for name in ["archive.py", "replay.py", "tests.py", "Challenge.md", "../Plan.md", "../Freeze.json"]}


def days(a, b):
    return [a + i * DAY for i in range((b-a).days + 1)]


def schedule(when):
    a, b = PERIODS[when]
    return [d for d in days(a, b - 6 * DAY) if d.weekday() == 0]


def options(tape, asof, forbidden=None):
    turnover, strength = {}, {}
    for token, asset in tape.days.items():
        if token == forbidden:
            continue
        # The 29th day sets the baseline close, outside the 28-day turnover window.
        trailing = [asset.get(asof - n * DAY) for n in range(2, 31)]
        if None in trailing or trailing[0].turnover < 1_000_000:
            continue
        turnover[token] = statistics.median(x.turnover for x in trailing[:-1])
        strength[token] = Fraction(trailing[0].closing) / Fraction(trailing[-1].closing)
    busy = sorted(turnover, key=lambda k: (-turnover[k], k))[:6]
    slots = min(3, sum(strength[k] > 1 for k in busy)) if len(busy) == 6 else 0
    rank = lambda symbols: sorted(symbols, key=lambda k: (-strength[k], k))[:slots]
    pair = {label: rank(src) for label, src in (("wide", strength), ("narrow", busy))}
    ensure(all(len(x) == slots and all(strength[t] > 1 for t in x) for x in pair.values()), "ranking")
    return dict(pair, roster=sorted(turnover), busy=busy)


def admitted(tape, token, t, amount):
    ref = tape.days[token].get(t - 2 * DAY)
    if amount < USD * (1 if token == "DOGE" else 5):
        return "size"
    if ref is None:
        return "missing_capacity"
    return "" if amount * 100 <= USD * ref.turnover else "capacity"


def credits(principal, px0, px1, bps):
    gross = int(principal * px1 // px0)
    return gross, gross * (10000-bps) // 10000


def run(tape, period, bps, mode, arm, signals, omit=None):
    key = dict(period=period, bps=bps, mode=mode, arm=arm)
    first, last = PERIODS[period]
    mon = schedule(period)
    start = cash = peak = 8 * USD if mode == "pilot" else START
    paid = fees = net = month_net = lost_marks = 0
    risk = Fraction(0)
    active = {}
    events, history, attempts, missing = [], [], [], []
    for dt in days(first, last):
        if dt in mon and (mode != "passive" or dt == mon[0]):
            ensure(not active, "openings overlap")
            charge = (3100 * USD if mode in ("fixed", "passive")
                      else cash * 775 // (10000 * CENT) * CENT)
            tokens = ["BNB", "BTC", "ETH"] if mode == "passive" else signals[dt][arm]
            for token in tokens:
                if omit == (dt.isoformat(), token):
                    continue
                openpx = tape.openings.get((token, dt))
                principal = charge * 10000 // (10000+bps)
                reason = ("funds" if charge > cash else "missing_open" if openpx is None else
                          admitted(tape, token, dt, principal))
                if reason:
                    attempts.append((str(dt), token, reason))
                    continue
                active[token] = (dt, openpx, charge, principal)
                cash -= charge
                ensure(cash >= 0, "overspend")
        ending = (dt.weekday() == 6 if mode != "passive" else dt == mon[-1] + 6 * DAY)
        if ending:
            for token in sorted(active):
                entry, price, debit, principal = active[token]
                close = tape.closings.get((token, dt))
                if close is None:
                    missing.append((str(dt), token, "no_sale"))
                    break
                gross, credit = credits(principal, price, close, bps)
                why = admitted(tape, token, dt, gross)
                if why:
                    missing.append((str(dt), token, why))
                    break
                net += credit - debit
                month_net += credit - debit
                cash += credit
                fees += debit - principal + gross - credit
                events.append(dict(key, entry=str(entry), exit=str(dt), symbol=token, debit=debit,
                                   principal=principal, gross=gross, credit=credit, net=credit-debit))
                del active[token]
        if missing:
            break
        basis = sum(v[2] for v in active.values())
        ensure(cash + paid + basis == start + net, "unbalanced")
        end_month = dt.month != (dt+DAY).month
        if end_month and mode == "payout":
            amount = max(0, min(4000 * USD, cash, cash + basis - START)) // CENT * CENT
            cash -= amount
            paid += amount
        else:
            amount = 0
        marked = cash
        for token, (_, price, _, principal) in active.items():
            current = tape.closings.get((token, dt))
            if current is None:
                lost_marks += 1
                marked = None
                break
            marked += credits(principal, price, current, bps)[1]
        if marked is not None:
            total = marked + paid
            peak = max(peak, total)
            risk = max(risk, Fraction(peak-total, peak))
        if end_month:
            history.append(dict(key, month=dt.strftime("%Y-%m"), net=month_net, cash=cash,
                                basis=basis, paid=amount, marked=marked))
            month_net = 0
    if not missing:
        ensure(not active and cash + paid == start + net and len(history) == (18 if period == "early" else 16),
               "settlement")
        ensure(sum(row["net"] for row in history) == sum(row["net"] for row in events) == net, "sales ledger")
    elapsed = [row["net"] for row in history]
    value = lambda k: history[k-1]["cash"] + history[k-1]["basis"] if len(history) >= k else None
    summary = dict(key, start=start, cash=cash if not missing else None, net=net if not missing else None,
                   paid=paid, costs=fees, sales=len(events), denied=len(attempts), unpriced=len(missing),
                   dd_ppm=None if lost_marks or missing else int(risk*USD),
                   worst=min(elapsed, default=None), hits=sum(x >= 4000 * USD for x in elapsed),
                   losing=sum(x < 0 for x in elapsed), m12=value(12), m16=value(16))
    other = dict(key, gaps=missing, lost_marks=lost_marks,
                 denials=dict(Counter(d[-1] for d in attempts)), open_at_stop=sorted(active),
                 largest=best(events), contributors=contributions(events))
    return summary, events, history, other


def best(sales):
    return min(sales, key=lambda z: (-z["net"], z["entry"], z["symbol"]), default=None)


def contributions(sales):
    totals = Counter()
    for s in sales:
        totals[s["symbol"]] += s["net"]
    return dict(totals)


def paired(period, bps, side):
    key = dict(period=period, bps=bps)
    if any(x[0]["unpriced"] for x in side.values()):
        return dict(key, paired=False, reason="unresolved")
    diffs = []
    changes = common = 0
    intervals = []
    for day in schedule(period):
        n, w = [{e["symbol"]: e["net"] for e in side[label][1] if e["entry"] == str(day)}
                for label in ("narrow", "wide")]
        if len(n) != len(w):
            return dict(key, paired=False, reason="unequal funding")
        for token in set(n) & set(w):
            ensure(n[token] == w[token], "same name changed")
        common += len(set(n) & set(w))
        changes += len(set(w) - set(n))
        if set(n) != set(w):
            intervals.append((day - DAY*30, day + DAY*6))
        diffs.append((str(day), sum(w.values()) - sum(n.values())))
    last = date.min
    separated = 0
    for low, high in intervals:
        if low > last:
            last = high
            separated += 1
    total = sum(x for _, x in diffs)
    endgap = side["wide"][0]["net"] - side["narrow"][0]["net"]
    ensure(total == endgap, "paired difference")
    months = [w["net"]-n["net"] for w,n in zip(side["wide"][2], side["narrow"][2], strict=True)]
    ensure(sum(months) == total, "paired settlement")
    strongest = max(diffs, key=lambda z: z[1])
    six = [(diffs[i][0], sum(x for _,x in diffs[i:i+6])) for i in range(len(diffs)-5)]
    cluster = max(six, key=lambda z: z[1])
    return dict(key, paired=True, weeks=len(diffs), changed_weeks=len(intervals), common=common,
                switched=changes, net_difference=total, higher=sum(x>0 for _,x in diffs),
                lower=sum(x<0 for _,x in diffs), wider_winning_months=sum(x>0 for x in months),
                wider_losing_months=sum(x<0 for x in months), strongest=strongest,
                excluding_week=total-strongest[1], best_six=cluster, excluding_six=total-cluster[1],
                disjoint_changed=separated, first_half=sum(months[:len(months)//2]),
                second_half=sum(months[len(months)//2:]))


def rows_csv(rows):
    text = io.StringIO(newline="")
    out = csv.DictWriter(text, fieldnames=rows[0].keys(), lineterminator="\n")
    out.writeheader()
    out.writerows(rows)
    return text.getvalue().encode("ascii")


def calculate(tape):
    summaries, trades, months, extra, checks, signals = [], [], [], [], [], []
    for period in PERIODS:
        base = {t: options(tape, t) for t in schedule(period)}
        for t, ob in base.items():
            signals.append(dict(period=period, entry=str(t),
                                **{k:" ".join(v) for k,v in ob.items()}))
        for bps in (20,50):
            def take(mode, arm, choices=base, omit=None):
                result = run(tape, period, bps, mode, arm, choices, omit)
                summaries.append(result[0])
                trades.extend(result[1])
                months.extend(result[2])
                extra.append(result[3])
                return result
            controls = {arm:take("fixed",arm) for arm in ("narrow", "wide")}
            checks.append(paired(period, bps, controls))
            take("passive","hold")
            take("payout","wide")
            for arm in ("narrow", "wide"):
                take("pilot",arm)
                original = take("compound",arm)
                sale = best(original[1])
                if not original[0]["unpriced"] and sale:
                    take("skip",arm,omit=(sale["entry"],sale["symbol"]))
                if arm == "wide" and not original[0]["unpriced"] and sale:
                    total = contributions(original[1])
                    remove = min(total, key=lambda name: (-total[name],name))
                    without = {t:options(tape,t,remove) for t in base}
                    for arm2 in ("narrow","wide"):
                        take("exclude",arm2,without)
    return {"Coverage.json":bake(tape.receipt()), "Accounts.csv":rows_csv(summaries),
            "Trades.csv":rows_csv(trades), "Monthly.csv":rows_csv(months),
            "Signals.csv":rows_csv(signals), "Diagnostics.json":bake(extra), "Checks.json":bake(checks)}


def stamp():
    return datetime.now(timezone.utc).isoformat()


def write_new(path, body):
    with path.open("xb") as dest:
        dest.write(body)


def main():
    action, = sys.argv[1:]
    ensure(action in ("lock","score","verify"), "mode")
    files = metadata()
    lock = HERE / "Lock.json"
    if action == "lock":
        write_new(lock, bake(dict(utc=stamp(), files=files)))
        print("Locked", digest(lock.read_bytes()))
        return
    ensure(json.loads(lock.read_text())["files"] == files, "method changed")
    output = HERE / "Receipt.json"
    if action == "score":
        write_new(HERE / "Started.json", bake(dict(utc=stamp(), seal=digest(lock.read_bytes()))))
    evidence = calculate(Book().read())
    if action == "score":
        for name, body in evidence.items():
            write_new(HERE / name, body)
        write_new(output, bake(dict(utc=stamp(), files={k:digest(v) for k,v in evidence.items()},
                                    lock=digest(lock.read_bytes()), started=digest((HERE/"Started.json").read_bytes()))))
    rec = json.loads(output.read_bytes())
    ensure(digest(lock.read_bytes()) == rec["lock"] and rec["started"] == digest((HERE/"Started.json").read_bytes()),
           "receipt")
    for name, body in evidence.items():
        ensure(body == (HERE / name).read_bytes() and digest(body)==rec["files"][name], name)
    print("Verified", len(evidence), "outputs", digest(output.read_bytes()))


if __name__ == "__main__":
    main()
