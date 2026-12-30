"""PIP-169. One shared paper position per account. No network or live imports."""
from collections import Counter
import csv
from datetime import date, timedelta
from fractions import Fraction
from hashlib import sha256
from io import StringIO
import json
import math
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parent.parent
PROTOCOL = "a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0"
PLAN = "90888fd2e6cb606c30b273644c2568b8988e4a574f4775eef440c623461a6b49"
START = 8_000_000
TICKET = 620_000
RATES = {"standard": (20, 3100), "stress": (50, 6200)}
STYLES = ("momentum", "reversal", "pressure")
POLICIES = ("cautious", "prior", "pooled", *STYLES, "matched_momentum", "matched_prior")
DAY = timedelta(days=1)
EPOCH = date(1970, 1, 1)
BAR = struct.Struct("<7d")
FIELDS = ("group", "phase", "cost", "policy", "day", "week", "style", "symbol",
          "reason", "entry", "exit", "gap", "gross", "charge", "net", "settled", "available")


def check(condition, msg="Check failed"):
    if not condition:
        raise ValueError(msg)


def digest(data):
    return sha256(data).hexdigest()


def read(path, expected):
    check(path.resolve() == path and path.is_file())
    data = path.read_bytes()
    check(digest(data) == expected, "Fingerprint mismatch " + path.name)
    return data


def save(name, data):
    path = HERE / name
    check(path.resolve() == path and path.parent == HERE)
    if not path.exists():
        with path.open("xb") as f:
            f.write(data)
    check(path.read_bytes() == data, "Original retained, change refused " + name)
    return digest(data)


def printable(obj):
    return (json.dumps(obj, ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def as_csv(rows):
    output = StringIO(newline="")
    out = csv.DictWriter(output, FIELDS, lineterminator="\n")
    out.writeheader()
    out.writerows(rows)
    return output.getvalue().encode("ascii")


def days(a, b):
    return [a + DAY * k for k in range((b - a).days)]


def monday(d):
    return d - DAY * d.weekday()


def hour(d, h=0):
    return (d - EPOCH).days * 24 + h


def stamp(t):
    return f"{EPOCH + DAY * (t // 24)}T{t % 24:02d}:00Z"


def load(group, proof):
    base = LAB / "inputs"
    doc = json.loads(read(base / (group + ".json"), proof["json"]))
    raw = read(base / (group + ".bin"), proof["bin"])
    check(doc["sha"] == proof["bin"] and doc["group"] == group)
    check(doc["start"] % 86400 == 0 and doc["end"] - doc["start"] == 3600 * doc["hours"])
    check(len(raw) == doc["hours"] * 7 * BAR.size and len(set(doc["symbols"])) == 7)
    series = {}
    missing = {}
    for j, symbol in enumerate(doc["symbols"]):
        series[symbol] = {}
        missing[symbol] = 0
        for k in range(doc["hours"]):
            x = BAR.unpack_from(raw, (j * doc["hours"] + k) * BAR.size)
            at = doc["start"] // 3600 + k
            if not any(x):
                missing[symbol] += 1
                series[symbol][at] = None
                continue
            o, hi, lo, c, q, n, buy = x
            check(all(map(math.isfinite, x)))
            check(0 < lo <= min(o, c) <= max(o, c) <= hi and min(q, n) > 0)
            check(n.is_integer() and 0 <= buy <= q)
            series[symbol][at] = x
    return series, missing


def exact(v):
    return Fraction(str(v))


def rank(series, d):
    """Use precisely D-25 through D-2. One full hour separates data and choice."""
    ratios = {}
    flows = {}
    for s, table in series.items():
        history = [table[k] for k in range(hour(d, -25), hour(d, -1))]
        if None in history:
            continue
        ratios[s] = exact(history[-1][3]) / exact(history[0][0])
        # Source volumes are stored as doubles. Treat their printed decimals exactly.
        flows[s] = (sum(exact(x[6]) for x in history) /
                    sum(exact(x[4]) for x in history))
    if len(ratios) < 4:
        return {s: None for s in STYLES}, len(ratios)
    return {
        "momentum": min(ratios, key=lambda s: (-ratios[s], s)),
        "reversal": min(ratios, key=lambda s: (ratios[s], s)),
        "pressure": min(flows, key=lambda s: (-flows[s], s)),
    }, len(ratios)


def settle(entry, exit_price, cost):
    """Gross P&L, total deductions, after-cost P&L in microdollars."""
    bp, fee = RATES[cost]
    proceeds = TICKET * exact(exit_price) / exact(entry)
    gross = math.floor(proceeds) - TICKET
    net = math.floor(proceeds * Fraction(10000 - bp, 10000) ** 2) - TICKET - 2 * fee
    return gross, gross - net, net


def offer(series, d, s, yesterday):
    """Independent daily test opportunity. Unobserved exits are never zero."""
    if s is None:
        return {"reason": "no_signal"}
    if s == yesterday:
        return {"reason": "repeat"}
    tape = series[s]
    a, b = hour(d, 1), hour(d, 22)
    if tape[a] is None:
        return {"reason": "no_entry"}
    for t in range(a + 1, b + 1):
        if tape[t] is None:
            return {"reason": "unpriced", "entry": str(tape[a][0]), "gap": stamp(t)}
    return {"reason": "closed", "entry": str(tape[a][0]), "exit": str(tape[b][0])}


def observe(series, first, right):
    records = {}
    yesterday, _ = rank(series, first - DAY)
    for d in days(first, right):
        current, n = rank(series, d)
        offers = {}
        for style in STYLES:
            event = offer(series, d, current[style], yesterday[style])
            if event["reason"] == "closed":
                pnl = settle(event["entry"], event["exit"], "standard")[2]
            else:
                pnl = None if event["reason"] == "unpriced" else 0
            offers[style] = dict(event, symbol=current[style], standard=pnl)
        records[d] = {"eligible": n, "styles": offers}
        yesterday = current
    return records


def week_net(records, start):
    values = {}
    for style in STYLES:
        row = [records[d]["styles"][style]["standard"] for d in days(start, start + 7 * DAY)]
        values[style] = sum(row) if None not in row else None
    return values


def choose(records, week):
    check(week.weekday() == 0)
    old = week_net(records, week - 14 * DAY)
    latest = week_net(records, week - 7 * DAY)
    prior = pooled = cautious = None
    status = "unpriced"
    if None not in latest.values():
        prior = max(STYLES, key=latest.get)
        if None not in old.values():
            pooled = max(STYLES, key=lambda s: old[s] + latest[s])
            best = max(STYLES, key=lambda s: min(old[s], latest[s]))
            if min(old[best], latest[best]) > 0:
                cautious = best
            status = "active" if cautious else "insufficient"
    choices = {s: s for s in STYLES}
    choices.update(cautious=cautious, prior=prior, pooled=pooled,
                   matched_momentum="momentum" if cautious else None,
                   matched_prior=prior if cautious else None)
    return {"older": old, "latest": latest, "status": status, "choices": choices}


def hold(series, left, right, cost):
    sol, = [s for s in series if s[:-4] == "SOL"]
    tape = series[sol]
    a, b = hour(left, 1), hour(right, -1)
    result = {"entry_hour": stamp(a), "exit_hour": stamp(b),
              "intermediate_missing": sum(tape[t] is None for t in range(a+1, b))}
    if tape[a] is None or tape[b] is None:
        return dict(result, net=None)
    gross, charge, net = settle(tape[a][0], tape[b][0], cost)
    return dict(result, entry=str(tape[a][0]), exit=str(tape[b][0]),
                gross=gross, charge=charge, net=net, ending=START+net)


def account(group, phase, cost, policy, dates, records, weeks):
    """Consume standard weekly choices, then book fills under this account's own costs."""
    fee = RATES[cost][1]
    settled = available = peak = START
    draw = 0
    prev = None
    rows = []
    held = None
    assets = Counter()
    contributions = Counter()
    for d in dates:
        week = monday(d)
        style = weeks[week]["choices"][policy]
        obs = records[d]["styles"][style] if style else None
        symbol = obs["symbol"] if obs else None
        entry = exit_price = gap = None
        gross = charge = net = 0
        if held:
            reason = "halted"
            gross = charge = net = None
        elif style is None:
            reason = "cash"
        elif obs["reason"] in ("no_signal", "repeat"):
            reason = obs["reason"]
        elif symbol == prev:
            reason = "account_repeat"
        elif TICKET + 2 * fee > min(820_000, settled // 10):
            reason = "funding"
        elif obs["reason"] == "no_entry":
            reason = "no_entry"
        elif obs["reason"] == "unpriced":
            reason = "unpriced"
            entry, gap = obs["entry"], obs["gap"]
            available = settled - TICKET - fee
            held = {"day": str(d), "symbol": symbol, "gap": gap,
                    "available_after_entry": available, "after_sell_reserve": available - fee}
            gross = charge = net = None
        else:
            check(obs["reason"] == "closed")
            reason = "closed"
            entry, exit_price = obs["entry"], obs["exit"]
            gross, charge, net = settle(entry, exit_price, cost)
            settled += net
            check(settled >= 0)
            available = settled
            peak = max(peak, settled)
            draw = max(draw, peak - settled)
            assets[symbol] += 1
            contributions[symbol] += net
        prev = symbol if reason == "closed" else None
        rows.append(dict(group=group, phase=phase, cost=cost, policy=policy,
                         day=str(d), week=str(week), style=style, symbol=symbol, reason=reason,
                         entry=entry, exit=exit_price, gap=gap, gross=gross, charge=charge, net=net,
                         settled=None if held else settled, available=available))
    tally = Counter(r["reason"] for r in rows)
    closed = [r for r in rows if r["reason"] == "closed"]
    pnl = sum(r["net"] for r in closed)
    check(settled == START + pnl and sum(tally.values()) == len(dates))
    check(len(set(r["day"] for r in closed)) == len(closed))
    best = max((r["net"] for r in closed), default=0)
    top = max(contributions.values(), default=0)
    weekly = Counter(weeks[w]["choices"][policy] or "cash" for w in weeks)
    result = dict(days=len(dates), weekly=dict(weekly), decisions=dict(tally), sales=len(closed),
                  purchases=len(closed)+int(bool(held)), unresolved=held,
                  booked=pnl, gross=sum(r["gross"] for r in closed),
                  deductions=sum(r["charge"] for r in closed),
                  sale_proceeds=sum(TICKET + fee + r["net"] for r in closed),
                  paid_to_enter=(TICKET+fee)*(len(closed)+int(bool(held))),
                  net=None if held else pnl, ending=None if held else settled, available=available,
                  without_best_sale=None if held else pnl-max(0, best),
                  without_best_asset=None if held else pnl-max(0, top),
                  winners=sum(r["net"] > 0 for r in closed), distinct=len(assets),
                  assets=dict(assets), contributions=dict(contributions), draw=draw)
    check(result["gross"] - result["deductions"] == pnl)
    check(START - result["paid_to_enter"] + result["sale_proceeds"] == available)
    return result, rows


def compare(accounts, passive, phase):
    trial = accounts["cautious"]
    rivals = {s: a["net"] for s, a in accounts.items() if s != "cautious"}
    rivals.update(cash=0, sol=passive["net"])
    differences = {k: None if v is None or trial["net"] is None else trial["net"]-v
                   for k, v in rivals.items()}
    failed = ["control_" + k for k, v in differences.items()
              if k not in ("pressure", "reversal") and (v is None or v <= 0)]
    for test in ("without_best_sale", "without_best_asset"):
        if trial[test] is None or trial[test] <= 0:
            failed.append(test)
    if phase == "later" and trial["sales"] < 100:
        failed.append("sales")
    if trial["unresolved"]:
        failed.append("unresolved")
    return {"delta": differences, "failed": failed, "passed": not failed}


def diagnostic(dates, observations, weeks):
    raw_n = unique_n = collided = repeated = no_signal = 0
    for d in dates:
        events = observations[d]["styles"].values()
        syms = [x["symbol"] for x in events if x["symbol"]]
        raw_n += len(syms)
        unique_n += len(set(syms))
        collided += len(syms) != len(set(syms))
        repeated += sum(x["reason"] == "repeat" for x in events)
        no_signal += sum(x["reason"] == "no_signal" for x in events)
    return dict(weeks=len(weeks), reviewed=len(dates), raw_choices=raw_n, unique_date_asset=unique_n,
                collision_dates=collided, raw_repeats=repeated, no_signal=no_signal,
                week_status=dict(Counter(x["status"] for x in weeks.values())),
                active_dates=sum(weeks[monday(d)]["status"] == "active" for d in dates),
                eligible_count=dict(Counter(observations[d]["eligible"] for d in dates)))


def common_sol(all_rows):
    # A time key is a daily decision plus SOL irrespective of quote currency.
    buys = {}
    for r in all_rows:
        if r["reason"] not in ("closed", "unpriced") or r["symbol"][:-4] != "SOL":
            continue
        key = (r["cost"], r["policy"], r["group"], r["phase"])
        buys.setdefault(key, set()).add(r["day"])
    out = {}
    for cost in RATES:
        for policy in POLICIES:
            for phase_a in ("validation", "later"):
                for phase_b in ("validation", "later"):
                    first = buys.get((cost, policy, "majors", phase_a), set())
                    second = buys.get((cost, policy, "solana", phase_b), set())
                    out["/".join((cost, policy, phase_a, phase_b))] = sorted(first & second)
    return out


def run():
    read(HERE / "Plan.md", PLAN)
    protocol = json.loads(read(LAB / "protocol.json", PROTOCOL))["data"]
    check(protocol["start"] == START)
    check(tuple(tuple(r) for r in protocol["scenarios"][:2]) ==
          tuple((k, *v) for k, v in RATES.items()))
    windows, shadows, selected, holes = {}, {}, {}, {}
    all_rows = []
    for group in ("majors", "solana"):
        tape, holes[group] = load(group, protocol["sources"][group])
        bounds = [date.fromisoformat(x+"-01") for x in protocol["periods"][group][1:]]
        recorded = observe(tape, monday(bounds[0])-14*DAY, bounds[-1])
        shadows[group] = {str(d): v for d, v in recorded.items()}
        for phase, left, right in zip(("validation", "later"), bounds[:-1], bounds[1:], strict=True):
            k = group + "/" + phase
            dates = days(left, right)
            weeks = {w: choose(recorded, w) for w in sorted(set(map(monday, dates)))}
            selected[k] = {str(w): v for w, v in weeks.items()}
            windows[k] = {"left": str(left), "right_exclusive": str(right),
                          "status": diagnostic(dates, recorded, weeks)}
            for cost in RATES:
                passive = hold(tape, left, right, cost)
                accounts = {}
                for policy in POLICIES:
                    accounts[policy], rows = account(group, phase, cost, policy, dates, recorded, weeks)
                    all_rows.extend(rows)
                test = compare(accounts, passive, phase)
                windows[k][cost] = dict(accounts=accounts, sol=passive, cash=START, comparison=test)
        del tape
    files = {"Decisions.csv": as_csv(all_rows), "Shadows.json": printable(shadows),
             "Monday.json": printable(selected)}
    result = {"plan": PLAN, "protocol": PROTOCOL, "method": digest(Path(__file__).read_bytes()),
              "sources": {g: {ext: h for ext, h in v.items() if ext != "jsonl"}
                          for g, v in protocol["sources"].items()},
              "files": {k: digest(b) for k, b in files.items()}, "units": "microdollars",
              "rows": len(all_rows), "all_tape_missing_hours": holes, "windows": windows,
              "same_policy_SOL_dates_majors_solana": common_sol(all_rows),
              "eligible_for_research": all(v[c]["comparison"]["passed"]
                                          for v in windows.values() for c in RATES)}
    files["Results.json"] = printable(result)
    return result, files


if __name__ == "__main__":
    check(sys.version_info[:2] == (3, 12) and sys.flags.no_site and sys.flags.isolated
          and sys.dont_write_bytecode, "Use Python 3.12 -B -I -S")
    result, files = run()
    for name, body in files.items():
        print(name, save(name, body))
    print("rows", result["rows"], "eligible", result["eligible_for_research"])
    for k, v in result["windows"].items():
        print(k, v["status"])
        for case in RATES:
            print(case, "SOL", v[case]["sol"]["net"])
            for name, x in v[case]["accounts"].items():
                print(name, x["sales"], x["net"], x["booked"], x["available"], x["decisions"])
