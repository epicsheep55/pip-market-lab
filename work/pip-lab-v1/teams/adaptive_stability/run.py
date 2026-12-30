"""PIP-191, strictly offline diagnostic of the archived broad arm 11 schedule."""
from collections import Counter
import csv
from datetime import datetime, timezone
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from io import StringIO
import json
import math
from pathlib import Path
from statistics import fmean
import struct
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
PLAN = "9d9a7ec800d90ccec9e70add8cc4c63c793948742830deeeddcb6714e056fe0e"
INPUTS = "34e442621063a63c113005a9aff6e343d928699761ba56f7321a4d01c665493d"
P190 = "teams/price_room/"
WINDOWS = {"validation": ("2025-08", "2026-02"), "later": ("2026-02", "2026-08")}
PRICES = {"lower": (10, 310), "standard": (20, 3100)}
INITIAL, SIZE, HR = 8_000_000, 620_000, 3600
SYMBOLS = ("BNBUSDT", "BTCUSDT", "ETHUSDT", "SOLUSDT", "TAOUSDT", "XRPUSDT", "ZECUSDT")
BAR = struct.Struct("<7d")


def check(predicate, reason):
    if not predicate:
        raise ValueError(reason)


def digest(data):
    return sha256(data).hexdigest()


def checked(f, h):
    check(f.resolve() == f and f.is_file() and 0 < f.stat().st_size < 10_000_000, f.name)
    b = f.read_bytes()
    check(digest(b) == h, f"changed {f.name}")
    return b


def canonical(value):
    return (json.dumps(value, allow_nan=False, sort_keys=True, indent=2) + "\n").encode("ascii")


def csv_data(rows):
    f = StringIO(newline="")
    w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return f.getvalue().encode("ascii")


def percent(v, base):
    return f"{Decimal(v) * 100 / Decimal(base):.6f}"


def stamp(text):
    return int(datetime.fromisoformat(text + "-01").replace(tzinfo=timezone.utc).timestamp())


def utc(value):
    return datetime.fromtimestamp(value, timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def ym(value):
    return utc(value)[:7]


def inputs():
    checked(HERE / "Plan.md", PLAN)
    pins = json.loads(checked(HERE / "Inputs.json", INPUTS))
    raw = {s: checked(LAB / s, h) for s, h in pins.items()}
    arm = json.loads(raw["run01/arm-11.json"])
    receipt = json.loads(raw["run01/receipt.json"])
    rule = json.loads(raw["protocol.json"])["data"]
    check(receipt["plan"] == arm["plan"] == pins["protocol.json"], "plan pin")
    check([x["sha"] for x in receipt["records"] if x["worker"] == 11] == [pins["run01/arm-11.json"]],
          "source worker")
    check(arm["arm"] == 11 and rule["hours"][10] == 24 and rule["arms"][10] == "Adaptive mix", "arm")
    check(rule["periods"]["majors"][1:] == ["2025-08", "2026-02", "2026-08"], "window")
    for k, (bp, fixed) in PRICES.items():
        check([k, bp, fixed] in rule["scenarios"], "original cost")
    for name in ("rules.py", "sim.py", "tape.py", "features.py"):
        check(pins["engine/" + name] == rule["rules"][name], name)
    for ext in ("bin", "json", "jsonl"):
        check(rule["sources"]["majors"][ext] == pins["inputs/majors." + ext], ext)
    proof = json.loads(raw[P190 + "Receipt.json"])
    check(proof["freeze"] == pins[P190 + "Freeze.json"], "PIP-190 freeze")
    for source in ("Grid.csv", "Sales.csv", "Coverage.json"):
        check(proof["sha256"][source] == pins[P190 + source], "PIP-190 " + source)
    b = arm["books"]["majors"]
    check(b["id"] == 11 and b["duration"] == 24 and b["label"] == rule["arms"][10], "source")
    return raw, b["outcomes"]


def eligibility(vectors):
    eligible = [j for j, x in enumerate(vectors) if x is not None]
    if len(eligible) < 4:
        return None, "insufficient"
    breadth = sum(vectors[j][2] > 0 for j in eligible) / len(eligible)
    if breadth >= 0.60:
        scores = [(-vectors[j][2], j) for j in eligible if min(vectors[j][1:3]) > 0]
        return min(scores)[1] if scores else None, "trend"
    if breadth <= 0.40:
        scores = [(vectors[j][11], j) for j in eligible if vectors[j][11] < -1.75 and vectors[j][9] < .4]
        return min(scores)[1] if scores else None, "reversal"
    return None, "neutral"


def valid(x):
    op, hi, lo, c, q, n, buy = x
    return (all(math.isfinite(v) for v in x) and 0 < lo <= min(op, c) <= max(op, c) <= hi
            and q > 0 and n > 0 and n.is_integer() and 0 <= buy <= q)


class Tape:
    def __init__(self, raw):
        m = json.loads(raw["inputs/majors.json"])
        self.start, self.end, self.n = m["start"], m["end"], m["hours"]
        self.data = raw["inputs/majors.bin"]
        check(tuple(m["symbols"]) == SYMBOLS and m["sha"] == digest(self.data), "tape binding")
        check(self.end - self.start == self.n * HR and len(self.data) == len(SYMBOLS) * self.n * BAR.size,
              "tape length")
        check(m["bar"] == "open high low close quote count takerQuote" and self.start % 86400 == 0, "tape fields")
        self.reviews = {}
        for count, line in enumerate(raw["inputs/majors.jsonl"].splitlines()):
            hour, _, v = json.loads(line)
            check(hour == 168 + 6 * count and len(v) == 7 and hour < self.n, "signal chronology")
            t = self.start + hour * HR
            if stamp("2025-08") <= t < stamp("2026-08"):
                self.reviews[t] = (v, *eligibility(v))
        check(len(self.reviews) == (stamp("2026-08") - stamp("2025-08")) // (6 * HR), "reviews missing")

    def bar(self, idx, t):
        check(self.start <= t < self.end and 0 <= idx < len(SYMBOLS) and t % HR == 0, "tape boundary")
        pos = idx * self.n + (t - self.start) // HR
        return BAR.unpack_from(self.data, pos * BAR.size)

    def coverage(self, a, b):
        total = 0
        missing = []
        for j, name in enumerate(SYMBOLS):
            closes = []
            for t in range(a - 168 * HR, b, HR):
                bar = self.bar(j, t)
                total += 1
                if not valid(bar):
                    missing.append([name, utc(t)])
                    closes.append(None)
                    continue
                if a <= t and t % (6 * HR) == 0:
                    prior = closes[-168:]
                    v = self.reviews[t][0][j]
                    if None in prior:
                        check(v is None, "unusable lookback")
                    else:
                        ma = fmean(prior[-24:])
                        std = math.sqrt(fmean((x - ma)**2 for x in prior[-24:]))
                        differences = [y - x for x, y in zip(prior[-15:-1], prior[-14:], strict=True)]
                        total_abs = sum(abs(x) for x in differences)
                        strength = sum(max(x, 0) for x in differences) / total_abs if total_abs else .5
                        last = prior[-1]
                        check(v is not None and (v[1], v[2], v[9], v[11]) == (
                            last / prior[-7] - 1, last / prior[-25] - 1, strength, (last - ma) / std if std else 0.),
                            "current or changed features")
                closes.append(bar[3])
        return {"checked_asset_hours_including_168h_warmup": total, "unusable": missing}


def spendable(cash, fixed):
    return SIZE + 2 * fixed <= min(cash // 10, 820000)


def before_fixed(ratio, bp):
    return math.floor(SIZE * ((10000 - bp) / 10000)**2 * ratio) - SIZE


def settle(tape, idx, decision):
    entry = decision + HR
    first = tape.bar(idx, entry)
    if not valid(first):
        return "no_entry", entry, None
    due = entry + 24 * HR
    for t in range(entry, due, HR):
        bar = tape.bar(idx, t)
        if not valid(bar):
            return "unpriced", t, None
        if bar[2] <= .85 * first[0]:
            return "stop", t, min(.85, bar[0] / first[0])
    last = tape.bar(idx, due)
    return ("time", due, last[0] / first[0]) if valid(last) else ("unpriced", due, None)


def sol(tape, start, end):
    j = SYMBOLS.index("SOLUSDT")
    a, b = start + HR, end - HR
    gaps = [utc(t) for t in range(a, b + HR, HR) if not valid(tape.bar(j, t))]
    check(not gaps, ("SOL unknown control", gaps))
    ratio = tape.bar(j, b)[0] / tape.bar(j, a)[0]
    return dict(entry=utc(a), sale=utc(b), hours_checked=(b - a) // HR + 1, missing=gaps, ratio=ratio.hex(),
                net={name: before_fixed(ratio, bp) - 2 * fee for name, (bp, fee) in PRICES.items()})


def csvread(raw, name, key):
    return [x for x in csv.DictReader(StringIO(raw[P190 + name].decode("ascii"))) if x["key"] == key]


def match(key, tape, source, sales, a, b):
    rows, audit, blocked, balances = [], Counter(), a - HR, {s: INITIAL for s in PRICES}
    for t in range(a, b, 6 * HR):
        features, idx, kind = tape.reviews[t]
        audit["reviews"] += 1
        if idx is None:
            continue
        audit["signals"] += 1
        if t <= blocked:
            audit["overlap"] += 1
            continue
        if t + 25 * HR >= b:
            audit["window_end"] += 1
            continue
        check(all(spendable(balances[s], f) for s, (_, f) in PRICES.items()), "ticket size changed")
        why, end, ratio = settle(tape, idx, t)
        audit[why] += 1
        check(ratio is not None, f"unresolved {utc(t)} {why}")
        i = len(rows)
        measured = dict(key=key, decision=t, symbol=SYMBOLS[idx], entry=t + HR, sale=end, reason=why,
                        principal=SIZE, entry_hex=tape.bar(idx, t + HR)[0].hex(),
                        sale_open_hex=tape.bar(idx, end)[0].hex(), sale_low_hex=tape.bar(idx, end)[2].hex(),
                        ratio_hex=ratio.hex(), worse_open=int(why == "stop" and ratio < .85))
        for bp in (0, 10, 20):
            measured["base_" + str(bp)] = before_fixed(ratio, bp)
        check(all(sales[i][col] == str(value) for col, value in measured.items()), f"PIP-190 sale {i+1}")
        event = dict(**measured, sequence=i + 1, branch=kind, entry_utc=utc(t + HR), sale_utc=utc(end),
                     sale_month=ym(end), cross_month=int(ym(t + HR) != ym(end)))
        for name, (bp, fee) in PRICES.items():
            gain = measured["base_" + str(bp)] - 2 * fee
            balances[name] += gain
            control = [t, SYMBOLS[idx], t + HR, end, why, SIZE, round(ratio, 12), gain, balances[name]]
            check(source[name]["trades"][i] == control, f"R1 mismatch {name} {i+1}")
            event[name] = gain
            event[name + "_balance"] = balances[name]
            event[name + "_debit"] = SIZE + fee
            event[name + "_credit"] = SIZE + fee + gain
            check(balances[name] >= 0, "cash")
        rows.append(event)
        blocked = end
    check(len(rows) == len(sales), "complete PIP-190 sales")
    for case, ref in source.items():
        check(ref["audit"] == dict(audit) and ref["unresolved"] is None and len(ref["trades"]) == len(rows)
              and ref["n"] == len(rows) and ref["net"] == balances[case] - INITIAL == ref["closed_net"],
              "R1 totals and coverage")
    return rows, dict(audit)


def drop_details(rows, case, start):
    history = [(start, INITIAL)]
    for row in rows:
        history.append((row["sale"], history[-1][1] + row[case]))
    hi = worst = worst_pct = 0
    by_amount, by_pct = (0, 0), (0, 0)
    for i, (moment, value) in enumerate(history):
        if value > history[hi][1]:
            hi = i
        decline = history[hi][1] - value
        pct = Fraction(decline, history[hi][1])
        if decline > worst:
            worst, by_amount = decline, (hi, i)
        if pct > worst_pct:
            worst_pct, by_pct = pct, (hi, i)

    def details(pair):
        top, low = pair
        peak_date, peak = history[top]
        trough_date, trough = history[low]
        regained = next((utc(t) for t, v in history[low:] if v >= peak), None)
        return dict(peak_utc=utc(peak_date), peak=peak, trough_utc=utc(trough_date), trough=trough,
                    fall=peak - trough, pct_of_peak=percent(peak - trough, peak),
                    peak_sale_index=top, trough_sale_index=low, recovered_utc=regained)
    return dict(largest_amount=details(by_amount), largest_pct=details(by_pct))


def monthly(rows, phase, case, a, b):
    months = sorted(set(ym(t) for t in range(a, b, 86400)))
    cash = balance = INITIAL
    out = []
    for key in months:
        opens = [r for r in rows if ym(r["entry"]) == key]
        closes = [r for r in rows if ym(r["sale"]) == key]
        carried = [r for r in rows if ym(r["entry"]) <= key < ym(r["sale"])]
        debit = sum(x[case + "_debit"] for x in opens)
        credit = sum(x[case + "_credit"] for x in closes)
        committed = sum(x[case + "_debit"] for x in carried)
        change = sum(x[case] for x in closes)
        previous = balance
        balance += change
        cash += credit - debit
        check(len(carried) <= 1 and balance == cash + committed, "month-end holdings")
        out.append(dict(window=phase, scenario=case, sale_month=key, purchases=len(opens), sales=len(closes),
                        winners=sum(x[case] > 0 for x in closes), losers=sum(x[case] < 0 for x in closes),
                        flat=sum(x[case] == 0 for x in closes), stops=sum(x["reason"] == "stop" for x in closes),
                        entries_last_month=sum(x["cross_month"] for x in closes),
                        settled_at_start=previous, net=change, pct_of_starting_settled=percent(change, previous),
                        settled_at_end=balance, entry_debits=debit, sale_credits=credit, free_cash_end=cash,
                        cost_still_open=committed, open_asset_at_end=carried[0]["symbol"] if carried else ""))
    check(balance == cash and cash == INITIAL + sum(r[case] for r in rows), "cash identity")
    return out


def swings(months):
    pairs = [dict(before=l["sale_month"], after=r["sale_month"], old_net=l["net"], new_net=r["net"],
                  difference=r["net"] - l["net"]) for l, r in zip(months, months[1:])]
    return dict(largest_downward=min((x for x in pairs if x["difference"] < 0),
                                     key=lambda x: x["difference"], default=None),
                largest_upward=max((x for x in pairs if x["difference"] > 0),
                                   key=lambda x: x["difference"], default=None),
                positive_to_negative=[x for x in pairs if x["old_net"] > 0 > x["new_net"]])


def funded(rows, case, solnet):
    fixed = PRICES[case][1]
    balance = INITIAL
    first_block = None
    for x in rows:
        if first_block is None and not spendable(balance, fixed):
            first_block = dict(sequence=x["sequence"], asset=x["symbol"], decision=utc(x["decision"]),
                               required=SIZE + 2 * fixed, maximum=min(balance // 10, 820000))
        balance += x[case]
    net = balance - INITIAL
    return dict(sales=len(rows), arithmetic_net=net, first_block=first_block,
                actual_schedule_net=net if first_block is None else None,
                arithmetic_end=balance, minimum_sales_met=len(rows) >= 100,
                beats_cash=first_block is None and net > 0, beats_sol=first_block is None and net > solnet,
                survives=first_block is None and net > max(0, solnet))


def contributions(rows, months, case, solnet):
    assets = Counter()
    by_branch = Counter()
    for x in rows:
        assets[x["symbol"]] += x[case]
        by_branch[x["branch"]] += x[case]
    top_month = max(months, key=lambda m: m["net"])
    bottom_month = min(months, key=lambda m: m["net"])
    name = min(assets, key=lambda s: (-assets[s], s))
    best = max(rows, key=lambda s: s[case])
    whole = funded(rows, case, solnet)
    keep = {
        "month": [x for x in rows if x["sale_month"] != top_month["sale_month"]],
        "asset": [x for x in rows if x["symbol"] != name],
        "month_or_asset": [x for x in rows if x["symbol"] != name and x["sale_month"] != top_month["sale_month"]],
        "sale": [x for x in rows if x["sequence"] != best["sequence"]]}
    omit = {}
    for k, subset in keep.items():
        result = funded(subset, case, solnet)
        result["removed_sales"] = len(rows) - len(subset)
        result["removed_net"] = whole["arithmetic_net"] - result["arithmetic_net"]
        omit[k] = result
    check(omit["month"]["removed_net"] == top_month["net"] and omit["asset"]["removed_net"] == assets[name] and
          omit["sale"]["removed_net"] == best[case], "omission arithmetic")
    return dict(whole=whole, by_asset=dict(assets), by_branch=dict(by_branch), best_asset=name,
                best_month=top_month["sale_month"], worst_month=bottom_month["sale_month"],
                best_sale=dict(symbol=best["symbol"], sale=best["sale_utc"], sequence=best["sequence"], net=best[case]),
                omissions=omit)


def describe(rows, months, scenario, solnet, start, original, grid):
    bp, fee = PRICES[scenario]
    solamount = solnet[scenario]
    attribution = contributions(rows, months, scenario, solamount)
    complete = attribution["whole"]
    n = len(rows)
    draw = drop_details(rows, scenario, start)
    gain = sum(r[scenario] for r in rows)
    values = [r[scenario] for r in rows]
    gross = sum(r["base_0"] for r in rows)
    base = sum(r[f"base_{bp}"] for r in rows)
    wins = sum(v > 0 for v in values)
    flat = values.count(0)
    debit = sum(x[scenario + "_debit"] for x in rows)
    credit = sum(x[scenario + "_credit"] for x in rows)
    check(complete["actual_schedule_net"] == gain == credit - debit, "funding")
    check(draw["largest_amount"]["fall"] == original["draw"] and wins == original["wins"]
          and flat == original["flat"] and gain - max(values) == original["without_best"]
          and original["hold_sol"] == solamount and len(months) == 6, "R1 metrics")
    # Both the original 12-place display and raw ratio are kept. Net always uses the raw ratio.
    display_cost = sum(math.floor(x[5] * x[6]) - x[5] - x[7] for x in original["trades"])
    check(display_cost == original["cost_total"], "archive gross display")
    expected = dict(n=n, bp=bp, f=fee, net=gain, sol=solamount, wins=wins, flat=flat, losses=n - wins - flat,
                    funded_cash=INITIAL + gain, debits=debit, credits=credit, fixed_total=n * 2 * fee,
                    proportional_total=gross - base, best=max(values), trim_n=n - 1, trim_net=gain - max(values),
                    wins_both=int(gain > max(0, solamount)), trim_wins_both=int(gain - max(values) > max(0, solamount)))
    check(all(grid[k] == str(v) for k, v in expected.items()), "PIP-190 prices and net")
    return dict(**expected, **attribution, gross=gross, archive_display_cost=display_cost, total_cost=gross - gain,
                pct_of_initial=percent(gain, INITIAL), drawdown=draw, swings=swings(months),
                net_per_month=[x["net"] for x in months], active_months=sum(m["sales"] > 0 for m in months),
                positive_months=sum(m["net"] > 0 for m in months), negative_months=sum(m["net"] < 0 for m in months),
                flat_months=sum(m["net"] == 0 for m in months), monthly_positive=all(m["net"] > 0 for m in months),
                beats_cash_and_sol=gain > max(0, solamount), cash_control=0)


def period(raw, tape, outcomes, phase, start, end):
    key = "majors|11|" + phase
    a, b = stamp(start), stamp(end)
    source = {x["scenario"]: x for x in outcomes if x["phase"] == phase and x["scenario"] in PRICES}
    check(set(source) == set(PRICES) and all(
        (x["group"], x["id"], x["start"], x["end"]) == ("majors", 11, start, end) and
        (x["bps"], x["fee"]) == PRICES[k] for k, x in source.items()), "scenario")
    counts = tape.coverage(a, b)
    check(not counts["unusable"], "input contains unusable hours")
    control = sol(tape, a, b)
    sales = csvread(raw, "Sales.csv", key)
    grid = csvread(raw, "Grid.csv", key)
    coverage = json.loads(raw[P190 + "Coverage.json"])[key]
    rows, audit = match(key, tape, source, sales, a, b)
    check(coverage["status"] == "ELIGIBLE" and not coverage["gaps"] and
          coverage["closed"] == len(rows) == coverage["scheduled"] and
          (coverage["start"], coverage["end_exclusive"]) == (a, b), "PIP-190 scope")
    summary = dict(interval=[utc(a), utc(b)], matched_sales=len(rows), audit=audit,
                   no_entry=audit.get("no_entry", 0), unresolved=audit.get("unpriced", 0),
                   order_size=SIZE, source=counts, sol_control=control,
                   cross_month=sum(r["cross_month"] for r in rows), sale_values_crosschecked=2 * len(rows),
                   stops=sum(r["reason"] == "stop" for r in rows),
                   earliest_entry=rows[0]["entry_utc"], latest_sale=rows[-1]["sale_utc"])
    all_months = []
    means = {}
    for scenario, (bp, fixed) in PRICES.items():
        [reference] = [r for r in grid if int(r["bp"]) == bp and int(r["f"]) == fixed]
        months = monthly(rows, phase, scenario, a, b)
        summary[scenario] = describe(rows, months, scenario, control["net"], a, source[scenario], reference)
        means[scenario] = {m["sale_month"]: m["net"] for m in months}
        all_months.extend(months)
    low, high = summary["lower"], summary["standard"]
    summary["months_positive_only_if_cheaper"] = [m for m, x in means["lower"].items()
                                                 if x > 0 and means["standard"][m] <= 0]
    summary["cheaper_difference"] = dict(gain=low["net"] - high["net"],
                                         fixed=high["fixed_total"] - low["fixed_total"],
                                         proportional=high["proportional_total"] - low["proportional_total"])
    check(low["gross"] == high["gross"] and low["net"] - high["net"] == high["total_cost"] - low["total_cost"],
          "cost attribution")
    return summary, rows, all_months


def produce():
    raw, outcomes = inputs()
    tape = Tape(raw)
    out = dict(study="PIP-191", script=digest(Path(__file__).read_bytes()), plan=PLAN, input_pins=INPUTS,
               precision="integer microdollars except decimal rates and binary64 price hex",
               scope="Previously examined broad arm 11. Each six-month interval starts with $8. No executable prices.")
    rows, months = [], []
    for phase, (start, end) in WINDOWS.items():
        out[phase], trades, monthly_values = period(raw, tape, outcomes, phase, start, end)
        rows.extend(trades)
        months.extend(monthly_values)
    docs = {"Matched.csv": csv_data(rows), "Monthly.csv": csv_data(months)}
    out["artifacts"] = {k: digest(v) for k, v in docs.items()}
    docs["Results.json"] = canonical(out)
    return docs


if __name__ == "__main__":
    check(sys.argv[1:] in ([], ["--record"]), "mode")
    for line in (HERE / "Frozen.sha256").read_text("ascii").splitlines():
        h, file = line.split()
        checked(HERE / file, h)
    for file, raw in produce().items():
        target = HERE / file
        if sys.argv[1:]:
            with target.open("xb") as output:
                output.write(raw)
        check(target.read_bytes() == raw, f"changed {file}")
        print("PASS", file, digest(raw))
