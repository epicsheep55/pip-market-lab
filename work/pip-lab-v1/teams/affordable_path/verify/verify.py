"""PIP-193. Independent offline reconstruction. Run with isolated CPython 3.12."""
from collections import Counter
import csv
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import fmean
import struct
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
PRICE = "teams/price_room/"
MONEY, OPEN, TICKET = 1_000_000, 8_000_000, 620_000
SYMS = "BNBUSDT BTCUSDT ETHUSDT SOLUSDT TAOUSDT XRPUSDT ZECUSDT".split()
PERIODS = {"validation": ("2025-08", "2026-02"), "later": ("2026-02", "2026-08")}
CASES = {"free": (0, 0), "lower": (10, 310), "standard": (20, 3100), "stress": (50, 6200)}
ARCHIVE = [
    "inputs/majors.bin", "inputs/majors.json", "run01/arm-11.json", "protocol.json",
    "engine/sim.py", "engine/rules.py", "engine/features.py", "engine/tape.py",
    "field/sample.py", "field/0.json", "field/1.json", "field/comparison-6.json",
    "teams/forward_recount/Receipt.json", "three_places/Source.json", "three_places/Reference.json",
    "teams/working_cost_examples/Sources.md", "teams/venue_fit/README.md",
    "teams/rebate_transfer/README.md", "teams/rebate_transfer/critic/Review.md", "fee_model/README.md",
    "pool_charges/README.md", "zero_pair/README.md", "teams/onchain/quotes/README.md",
    "teams/beebots/README.md", "teams/jev_accounts/What happened when Jev traded.md",
    "teams/pools_later/README.md", "teams/core/data/README.md",
] + [PRICE + name for name in ("Freeze.json", "Plan.md", "Schema.md", "Receipt.json",
                                "crosscheck/Agreement.json", "Sales.csv", "Grid.csv", "Envelope.json")]


def check(condition, message):
    if not condition:
        raise ValueError(message)


def read(file):
    return json.loads((LAB / file).read_bytes())


def fingerprint(file):
    return sha256((LAB / file).read_bytes()).hexdigest()


def saved(name, data):
    tmp = HERE / name
    encoded = (json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
    if not tmp.exists():
        with tmp.open("xb") as f:
            f.write(encoded)
    check(tmp.read_bytes() == encoded, "changed " + name)
    return fingerprint(tmp)


def seal():
    sources = {key: fingerprint(key) for key in ARCHIVE}
    code = {n: fingerprint(HERE / n) for n in ("verify.py", "Scope.md")}
    freeze = read(PRICE + "Freeze.json")
    receipt = read(PRICE + "Receipt.json")
    agree = read(PRICE + "crosscheck/Agreement.json")
    check(sources[PRICE + "Receipt.json"] == agree["lead_receipt"] and agree["differences"] == 0, "PIP-190")
    check(sources[PRICE + "Freeze.json"] == receipt["freeze"], "PIP-190 freeze")
    for group, files in (("design", ["Plan.md", "Schema.md"]), ("lab", [
            "inputs/majors.bin", "inputs/majors.json", "run01/arm-11.json", "protocol.json", "engine/sim.py"])):
        for file in files:
            check(sources[(PRICE if group == "design" else "") + file] == freeze[group][file], file)
    for file in ("Sales.csv", "Grid.csv", "Envelope.json"):
        check(sources[PRICE + file] == receipt["sha256"][file], file)
    for file in ("sim.py", "rules.py", "tape.py", "features.py"):
        check(sources["engine/" + file] == read("protocol.json")["data"]["rules"][file], file)
    check(sources["inputs/majors.bin"] == read("inputs/majors.json")["sha"], "binary data")
    forward = read("teams/forward_recount/Receipt.json")
    check(sources["field/comparison-6.json"] == forward["comparison_sha256"], "field")
    for number in ("0", "1"):
        check(sources["field/" + number + ".json"] == forward["opening_and_closing_inputs"][number]
              == read("field/comparison-6.json")["raw"][number], "field " + number)
    check(sources["three_places/Reference.json"] == read("three_places/Source.json")["sources"]["Reference.json"],
          "full filters")
    return dict(verification=code, archived=sources, phase="signed before independent counting", task="PIP-193")


def stamp(month):
    return int(datetime.fromisoformat(month + "-01").replace(tzinfo=UTC).timestamp())


def when(s):
    return datetime.fromtimestamp(s, UTC).isoformat()


def tape():
    head = read("inputs/majors.json")
    hours = head["hours"]
    check(head["start"] == stamp("2024-07") and head["end"] == stamp("2026-08")
          and head["end"] - head["start"] == hours * 3600 and head["symbols"] == SYMS, "header")
    seq = list(struct.iter_unpack("<7d", (LAB / "inputs/majors.bin").read_bytes()))
    check(len(seq) == hours * len(SYMS), "tape length")
    for row in seq:
        o, h, l, c, vol, count, buys = row
        check(all(map(math.isfinite, row)) and 0 < l <= min(o, c) <= max(o, c) <= h
              and 0 <= buys <= vol and min(vol, count) > 0, "missing or invalid bar")
    return head["start"], {s: seq[k*hours:(k+1)*hours] for k, s in enumerate(SYMS)}


def choose(data, t):
    # All known bars passed price, volume and continuity checks before selection.
    check(t >= 168 and t % 6 == 0, "lookback or UTC grid")
    history = {s: [b[3] for b in arr[t-168:t]] for s, arr in data.items()}
    gain = {s: v[-1]/v[-25]-1 for s, v in history.items()}
    breadth = sum(g > 0 for g in gain.values()) / len(history)
    ranks = []
    for s, v in history.items():
        if breadth >= .6 and v[-1] > v[-7] and gain[s] > 0:
            ranks.append((-gain[s], s))
        if breadth <= .4:
            level = fmean(v[-24:])
            dev = math.sqrt(fmean((c-level)**2 for c in v[-24:]))
            z = (v[-1]-level)/dev if dev else 0
            steps = [b-a for a, b in zip(v[-15:-1], v[-14:], strict=True)]
            distance = sum(abs(x) for x in steps)
            rsi = sum(x for x in steps if x > 0)/distance if distance else .5
            if z < -1.75 and rsi < .4:
                ranks.append((z, s))
    return min(ranks)[1] if ranks else None


def pre(r, bp):
    return math.floor(TICKET * ((10_000-bp)/10_000)**2 * r) - TICKET


def calendar(data, start, dates):
    a, end = [(stamp(s) - start)//3600 for s in dates]
    cursor = -1
    counts, ledger = Counter(), []
    for t in range(a, end, 6):
        counts["reviews"] += 1
        sym = choose(data, t)
        if sym is None:
            continue
        counts["signals"] += 1
        if t <= cursor:
            counts["overlap"] += 1
            continue
        if t+25 >= end:
            counts["window_end"] += 1
            continue
        bars = data[sym]
        buy, due = t+1, t+25
        price = bars[buy][0]
        cursor = next((k for k in range(buy, due) if bars[k][2] <= .85*price), due)
        reason = "time" if cursor == due else "stop"
        counts[reason] += 1
        price_ratio = bars[cursor][0] / price
        r = price_ratio if cursor == due else min(price_ratio, .85)
        times = [start + h*3600 for h in (t, buy, cursor)]
        row = dict(decision=times[0], entry=times[1], sale=times[2], symbol=sym,
                   reason=reason, principal=TICKET, entry_hex=price.hex(), sale_open_hex=bars[cursor][0].hex(),
                   sale_low_hex=bars[cursor][2].hex(), ratio_hex=r.hex(), worse_open=int(cursor < due and r < .85))
        row.update({"base_"+str(bp): pre(r, bp) for bp, _ in CASES.values()})
        ledger.append(row)
    sol = data["SOLUSDT"][end-1][0] / data["SOLUSDT"][a+1][0]
    return ledger, counts, sol


def priced_cases(phase, rows, counts, ratio):
    book = read("run01/arm-11.json")["books"]["majors"]
    check((book["id"], book["label"], book["duration"]) == (11, "Adaptive mix", 24), "original rule")
    original = {r["scenario"]:r for r in book["outcomes"] if r["phase"] == phase}
    for case in ("standard", "lower"):
        old = original[case]
        check(old["audit"] == counts and old["unresolved"] is None and len(rows)==old["n"], "audit " + case)
        balance = OPEN
        bp, f = CASES[case]
        check(pre(ratio, bp)-2*f == old["hold_sol"], "passive")
        for event, saved_row in zip(rows, old["trades"], strict=True):
            pnl = event["base_"+str(bp)] - 2*f
            check(min(820000, balance//10) >= TICKET + 2*f, "too small")
            balance += pnl
            fields = [event[n] for n in ("decision", "symbol", "entry", "sale", "reason", "principal")]
            check(fields + [round(float.fromhex(event["ratio_hex"]), 12), pnl, balance] == saved_row, "original")
        check(balance - OPEN == old["net"], "account")
    return {case: assess([r["base_"+str(bp)] for r in rows], [r["base_0"] for r in rows],
                         pre(ratio, bp), f) for case, (bp, f) in CASES.items()}


def blocked(changes, f):
    cash = OPEN
    for pos, delta in enumerate(changes):
        if TICKET+2*f > min(820000, cash//10):
            return (pos+1, cash)
        cash += delta-2*f
    return None


def assess(raw, zero, sol_pre, f):
    result = [d-2*f for d in raw]
    n = len(result)
    original = blocked(raw, f)
    best = max(0, max(result))
    trimmed = list(raw)
    if best:
        trimmed.pop(result.index(best))
    trim_block = blocked(trimmed, f)
    cash = OPEN+sum(result)
    receipt = sum(TICKET+d-f for d in raw)
    debits = n*(TICKET+f)
    check(receipt-debits == cash-OPEN, "debits and proceeds")
    return dict(n=n, base=sum(raw), net=cash-OPEN, sol=sol_pre-2*f, best=best,
                trim_n=len(trimmed), trim_net=sum(result)-best, wins=sum(x>0 for x in result),
                losses=sum(x<0 for x in result), flat=result.count(0), debits=debits,
                credits=receipt, funded_cash=None if original else cash,
                trim_funded_cash=None if trim_block else cash-best, arithmetic_end=cash,
                fixed_total=n*2*f, proportional_total=sum(zero)-sum(raw), sol_end=OPEN+sol_pre-2*f,
                funding_first_failed_purchase_and_balance=original, trim_failure=trim_block)


def limits(raw, sol):
    def top(test):
        lo, hi = -1, 100001
        while hi > lo+1:
            mid = (lo+hi)//2
            if test(mid):
                lo = mid
            else:
                hi = mid
        if lo < 0:
            return None
        check(test(lo) and not test(lo+1), "cap")
        return lo

    def margin(fee):
        return sum(raw)-len(raw)*2*fee-max(0, sol-2*fee)

    cash = top(lambda f: sum(raw) > 2*len(raw)*f)
    both = top(lambda f: margin(f) > 0)
    budget = top(lambda f: blocked(raw, f) is None)
    safe = min(budget, both) if budget is not None and both is not None else None
    return {"cap": cash, "joint_cap": both, "budget_cap": budget,
            "additional_fixed_from_310": safe-310 if safe is not None else None,
            "joint_margin_at_and_next": [margin(both), margin(both+1)] if both is not None else None,
            "first_block_above_budget": blocked(raw, budget+1) if budget is not None else None}


def match_price_room(phase, rows, cases, caps, trim):
    key = "majors|11|" + phase
    def records(name):
        with (LAB / PRICE / name).open("r", encoding="utf-8-sig", newline="") as f:
            return [line for line in csv.DictReader(f) if line["key"] == key]
    old = records("Sales.csv")
    for current, previous in zip(rows, old, strict=True):
        check({k:str(x) for k,x in current.items()} | {"key":key} == previous, "PIP-190 sales")
    grid = records("Grid.csv")
    for name, totals in cases.items():
        b, f = CASES[name]
        reference, = [g for g in grid if int(g["bp"]) == b and int(g["f"]) == f]
        for k, x in totals.items():
            if k in reference:
                check(reference[k] == ("" if x is None else str(x)), name+" grid "+k)
    reference, = [r for r in read(PRICE+"Envelope.json") if r["key"] == key and r["bp"] == 10]
    for k in ("cap", "joint_cap", "budget_cap"):
        check(reference[k] == caps[k], "PIP-190 "+k)
    for k in ("cap", "joint_cap"):
        check(reference["trim_"+k] == trim[k], "PIP-190 trim "+k)


def groups(rows, attribute):
    values = {}
    for row in rows:
        group = attribute(row)
        if group not in values:
            values[group] = dict(n=0, net=0, wins=0, stops=0)
        x = values[group]
        pnl = row["base_10"]-620
        x["n"] += 1
        x["net"] += pnl
        x["wins"] += int(pnl>0)
        x["stops"] += int(row["reason"]=="stop")
    nets = [v["net"] for v in values.values()]
    winner = max(values, key=lambda k: values[k]["net"])
    rest = [row["base_10"] for row in rows if attribute(row)!=winner]
    return dict(groups=values, profitable=sum(n>0 for n in nets), losing=sum(n<0 for n in nets),
                flat=nets.count(0), strongest=winner, remaining_trades=len(rest),
                remaining_net=sum(rest)-620*len(rest), remaining_first_failure=blocked(rest,310))


def filters():
    references = []
    for n in ("0", "1"):
        source = read("field/"+n+".json")
        event = source["attempts"][0]
        check(event["method"]=="exchangeInfo" and event["status"] == 200, "exchange metadata")
        floor = {s: int(Decimal(source["min"][s])*MONEY) for s in SYMS}
        references.append(dict(snap="field/"+n+".json", time=when(event["end"]), levels=floor,
                               market_condition="not retained"))
    markets = [x for x in read("three_places/Reference.json")["market"] if x["symbol"] in SYMS]
    check(len(markets) == len(set(m["symbol"] for m in markets)), "overlap")
    floor, times = {}, {}
    for m in markets:
        s = m["symbol"]
        rule, = m["notional"]
        check(m["status"] == "TRADING" and m["permitted"] and rule["filterType"] == "NOTIONAL"
              and rule["applyMinToMarket"] and rule["avgPriceMins"] == 5 and m["size"], "market filter")
        floor[s] = int(Decimal(rule["minNotional"])*MONEY)
        times[s] = m["asof"]
    references.append(dict(snap="three_places/Reference.json", time=times, levels=floor,
                           market_condition="applyMinToMarket true and avgPriceMins five"))
    return references


def compare(rows, levels):
    matched = [r for r in rows if r["symbol"] in levels]
    checks = {"entry":[], "gross_sale":[], "sale_after_entry_haircut":[], "sale_before_fixed":[],
              "net_credit":[]}
    for r in matched:
        floor = levels[r["symbol"]]
        ratio = float.fromhex(r["ratio_hex"])
        probes = [TICKET, TICKET*ratio, TICKET*.999*ratio, TICKET+r["base_10"], TICKET+r["base_10"]-310]
        for k, v in zip(checks, probes, strict=True):
            checks[k].append((v, floor))
    output = {"covered":len(matched), "uncovered":len(rows)-len(matched)}
    for k, vals in checks.items():
        output[k] = dict(below=sum(v < f for v,f in vals), at_or_above=sum(v >= f for v,f in vals),
                         floored_min=math.floor(min(v for v,_ in vals)),
                         floored_max=math.floor(max(v for v,_ in vals)))
    return output


def score():
    base, data = tape()
    windows, all_rows = {}, []
    observations = filters()
    for phase, dates in PERIODS.items():
        rows, audit, sol = calendar(data, base, dates)
        check(len(rows)==124, "expected original count")
        cases = priced_cases(phase, rows, audit, sol)
        raw = [r["base_10"] for r in rows]
        caps = limits(raw, pre(sol,10))
        trimmed = list(raw)
        trimmed.remove(max(trimmed))
        trim = limits(trimmed, pre(sol, 10))
        match_price_room(phase, rows, cases, caps, trim)
        months = groups(rows, lambda r: when(r["sale"])[:7])
        assets = groups(rows, lambda r: r["symbol"])
        check(len(months["groups"]) == 6, "expect six settlement months")
        windows[phase] = dict(dates_utc_inclusive_exclusive=dates, checks=audit, missing=0,
            series=cases, lower_caps=caps, remove_best_caps=trim, lower_by_month=months,
            lower_by_symbol=assets, worse_opens=sum(r["worse_open"] for r in rows),
            below_references={ref["snap"]:compare(rows,ref["levels"]) for ref in observations})
        all_rows.extend(rows)
    return dict(task="PIP-193", units="integer millionths of a dollar, USDT parity",
                cases_bp_micro_per_side=CASES, windows=windows, observations=observations,
                sales_by_asset=Counter(r["symbol"] for r in all_rows),
                both_windows_scale_check={ref["snap"]:compare(all_rows, ref["levels"]) for ref in observations},
                nominal_thresholds=dict(flat_change=pre(1.,10)-620,
                    first_positive_ratio_before_binary_rounding=(TICKET+621)/(TICKET*.999**2),
                    gross_ratio_for_five=5*MONEY/TICKET, after_buy_ratio_for_five=5*MONEY/(TICKET*.999)),
                signed_against="PIP-190 Sales, Grid, Envelope and original arm-11 standard and lower")


def main():
    check(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site
          and sys.dont_write_bytecode and not sys.flags.optimize, "Python 3.12 -B -I -S")
    check(len(sys.argv)==2 and sys.argv[1] in ("seal", "run"), "expected seal or run")
    proof = seal()
    if sys.argv[1] == "seal":
        output = HERE / "Before.json"
        if not output.exists():
            saved("Before.json", proof | {"utc":datetime.now(UTC).isoformat()})
    prior = read(HERE / "Before.json")
    check(bool(prior.pop("utc")) and prior == proof, "sealed inputs")
    if sys.argv[1] == "run":
        result = score()
        receipt = {"before":fingerprint(HERE / "Before.json"), "calculation":saved("Calculation.json",result),
                   "comparison":"Exact match for all 248 decisions, prices, sizes, stops and sales, four named cost cases and lower-rate caps",
                   "version":sys.version.split()[0]}
        check(seal() == proof, "input changed during run")
        print(saved("Receipt.json",receipt))
    else:
        print(fingerprint(HERE / "Before.json"))


if __name__ == "__main__":
    main()
