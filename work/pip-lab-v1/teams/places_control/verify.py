"""Cross-check both independently produced studies, endpoint bounds and custody-free exposure."""
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, ROUND_DOWN, getcontext
import json
from pathlib import Path
import sys

import control as lead

HERE = lead.HERE
SOURCE = lead.SOURCE
CRITIC = HERE / "critic"
getcontext().prec = 60


def same(a, b, label):
    if a != b:
        raise ValueError(f"{label} mismatch, expected {a!r}, found {b!r}")


def table(name):
    return list(lead.rows(HERE / name))


def dated(text):
    return date.fromisoformat(text)


def key(r):
    return r["window"], r["cost"]


def keep(source):
    data = [r for r in source if r["mode"] == "Keep" and r["excluded"] == ""]
    return lead.grouped(data, key)


def unique(rows, identity):
    data = {identity(r): r for r in rows}
    same(len(data), len(rows), "duplicated keys")
    return data


def comparison(pairs, shifts):
    def fields(r):
        return (*key(r), r["year"], r["shift"])

    frozen = unique([r for r in shifts if r["scenario"] == "frozen"], fields)
    omit = unique([r for r in shifts if r["scenario"] == "omit_keep_low"], fields)
    critic = unique(table("critic/Results.csv"), fields)
    same(set(frozen), set(critic), "rotation keys")
    grouped = lead.grouped(pairs, lambda r: (*key(r), r["shift"]))
    checked = 0
    for (w, c, year, n), r in frozen.items():
        block = [p for p in grouped[w, c, n] if year == "all" or p["exit"][:4] == year]
        without = omit[w, c, year, n]
        expected = dict(window=w, cost=c, year=year, shift=n,
                        lots=r["lots"], net=r["net"], original=r["keep"], starts=r["starts"],
                        early_dates=r["earlier_date"], earlier_years=r["earlier_year"],
                        nights=str(sum((dated(p["alt_exit"])-dated(p["entry"])).days for p in block)),
                        original_nights=str(sum((dated(p["exit"])-dated(p["entry"])).days for p in block)),
                        gap_fills=r["gaps"], low_fills=r["simulated_lows"],
                        stop_to_close=r["low_vs_close"], stop_to_stop_same_day=r["both_same_day_lows"],
                        omit_stop_original=without["keep"], omit_stop_shifted=without["net"])
        same(expected, critic[w, c, year, n], f"rotation {w} {c} {year} {n}")
        checked += len(expected)
    return dict(rows=len(frozen), fields=checked)


def price_result(cost, start, finish):
    multiplier = Decimal("0.996004") if cost == "standard" else Decimal("0.990025")
    debit = 626200 if cost == "standard" else 632400
    credit = (Decimal(620000)*multiplier*finish/start).to_integral_value(rounding=ROUND_DOWN)
    return int(credit)-debit


def check_clocks(pairs, bars):
    """Independently reproduce the critic's price bounds from Pairs.csv."""
    expected = unique(table("critic/Clock.csv"), lambda r: (*key(r), r["shift"]))
    blocks = lead.grouped(pairs, lambda r: (*key(r), r["shift"]))
    same(set(expected), set(blocks), "clock keys")
    count = 0
    totals = defaultdict(Counter)
    for (w,c,n), block in blocks.items():
        sums = Counter()
        for p in block:
            chosen, other = int(p["net"]), int(p["alt_net"])
            lo = hi = same_other = other
            same_keep = chosen
            sums["pairs"] += 1
            sums["chosen"] += chosen
            sums["base"] += other
            if p["reason"] == "stop":
                sums["original_low"] += 1
                original = bars[p["ticker"]]
                same_keep = price_result(c, original[p["entry"]]["open"], original[p["exit"]]["close"])
                if p["alt_exit"] < p["exit"]:
                    sums["earlier"] += 1
                elif p["alt_reason"] == "gap":
                    sums["final_open"] += 1
                else:
                    sums["unresolved"] += 1
                    peer = bars[p["alternative"]]
                    start = peer[p["entry"]]["open"]
                    end = peer[p["exit"]]
                    hit = end["low"]*100 <= start*85
                    sums["both_low" if hit else "survived"] += 1
                    lo = price_result(c, start, max(end["low"], Decimal("0.85")*start))
                    hi = price_result(c, start, end["high"])
                    same_other = price_result(c, start, end["close"])
                    lead.require(lo <= other <= hi, "outside modeled daily envelope")
            same((same_keep, same_other), (int(p["close_keep"]), int(p["close_alt"])), "repricing")
            sums["substitute_low"] += lo
            sums["substitute_high"] += hi
            sums["lead_floor"] += chosen-hi
            sums["lead_base"] += chosen-other
            sums["lead_ceiling"] += chosen-lo
        totals[w,c].update(sums)
        for k,v in expected[w,c,n].items():
            if k not in ("window","cost","shift"):
                same(sums[k], int(v), f"clock {w,c,n,k}")
                count += 1
    receipt = json.loads((CRITIC / "Clock.json").read_bytes())
    for summary in receipt["windows"]:
        for k, v in summary.items():
            if k not in ("window","cost"):
                same(totals[key(summary)][k], v, f"clock total {key(summary)} {k}")
    return dict(rows=len(expected), numeric_fields=count, paired_close_fields=2*len(pairs),
                gap_bounds_sum_11=[dict(window=w,cost=c,lower=t["lead_floor"], upper=t["lead_ceiling"])
                                   for (w,c), t in totals.items()])


def exposure(bars):
    original = lead.grouped(table("Original.csv"), key)
    daily = keep(lead.rows(SOURCE / "Daily.csv"))
    accounts = keep(json.loads((SOURCE / "Accounts.json").read_bytes()))
    decisions = keep(lead.rows(SOURCE / "Decisions.csv"))
    declined = keep(lead.rows(SOURCE / "Declined.csv"))
    sales = keep(lead.rows(SOURCE / "Sales.csv"))
    summaries = unique(table("Exposure.csv"), key)
    counts = Counter()
    budget = []
    for (w,c), ledger in original.items():
        fixed = 6200 if c == "standard" else 12400
        debit = 620000 + fixed
        stat = summaries[w,c]
        account, = accounts[w,c]
        peak = capital = 8000000
        realized_by_day = Counter()
        after = defaultdict(list)
        during = defaultdict(list)
        for number, r in enumerate(ledger,1):
            capital += int(r["net"])
            other = sales[w,c][number-1]
            extras = dict(costs=int(r["gross"])-int(r["net"]), fixed=fixed, credit=int(r["net"])+debit,
                          realized=capital, sequence=number, elapsed=(dated(r["exit"])-dated(r["entry"])).days)
            for k, v in extras.items():
                same(v, int(other[k]), f"sale {w,c,number,k}")
                counts["extra_sale_fields"] += 1
            realized_by_day[r["exit"]] += int(r["net"])
            for day in lead.interval(dated(r["entry"]), dated(r["exit"])):
                if day.isoformat() < r["exit"]:
                    after[day.isoformat()].append(r)
                    during[day.isoformat()].append(r["ticker"])
                elif r["reason"] not in lead.OPEN:
                    during[day.isoformat()].append(r["ticker"])
        total = 8000000
        day_rows = unique(daily[w,c],lambda r:r["date"])
        period = list(lead.interval(*lead.WINDOWS[w]))
        same(len(period), len(day_rows), "daily coverage")
        for day in period:
            d = day.isoformat()
            total += realized_by_day[d]
            expected_rows = after[d]
            cash = total - debit*len(expected_rows)
            equity = total + sum(price_result(c,bars[r["ticker"]][r["entry"]]["open"],bars[r["ticker"]][d]["close"])
                                  for r in expected_rows)
            peak = max(peak,equity)
            for field, value in dict(cash=cash,settled=total,positions=len(expected_rows),
                                     equity=equity,high=peak,draw=peak-equity).items():
                same(value, int(day_rows[d][field]), f"{w,c,d,field}")
                counts["daily_fields"] += 1
            counts["days"] += 1
        same(total, capital, "continuous settlement")
        for field, value in (("final",total),("peak",peak),("lot_days",sum(map(len,during.values()))),
                             ("held_days",sum(bool(v) for v in during.values())),("sales",len(ledger)),
                             ("rejected",int(stat["denied"])), ("max_positions", max(map(len,during.values()))),
                             ("fees",int(stat["cost_drag"])),("gross",int(stat["gross"])),
                             ("net",int(stat["net"])), ("stops",int(stat["stop"])+int(stat["gap"])),
                             ("missing",0)):
            same(value, account[field], f"account {w,c,field}")
            counts["account_fields"] += 1
        for year in range(period[0].year, period[-1].year+1):
            expected = sum(int(r["net"]) for r in ledger if r["exit"].startswith(str(year)))
            same(expected, account["per_year"][str(year)], f"calendar {w,c,year}")
            counts["account_years"] += 1
        calendar = unique(decisions[w,c], lambda r: r["date"])
        eligible = [d for d in period if d.weekday() == 0 and (period[-1]-d).days >= 6]
        same([d.isoformat() for d in eligible], list(calendar), "decision dates")
        for monday in eligible:
            d = monday.isoformat()
            s, t = (monday-2*lead.DAY).isoformat(), (monday-30*lead.DAY).isoformat()
            score = {n: bars[n][s]["close"]/bars[n][t]["close"] for n in bars}
            choices = sorted([n for n in score if score[n]>1],key=lambda n:(-score[n],n))
            values = dict(known_close=s, positive=str(len(choices)),top3=" ".join(choices[:3]),
                          open_after=" ".join(sorted(during[d])))
            for k,v in values.items():
                same(v, calendar[d][k], f"weekly {w,c,d,k}")
                counts["decision_fields"] += 1
            counts["decisions"] += 1
        refused = declined[w,c]
        same(len(refused), int(stat["denied"]), "refusals")
        if refused:
            last_sale = max(r["exit"] for r in ledger)
            proposed = [(d, name) for d, decision in calendar.items() if d>last_sale
                        and int(decision["positive"]) >= 6 for name in decision["top3"].split()]
            same(proposed, [(r["date"],r["ticker"]) for r in refused], "closed-account chronology")
            for denied in refused:
                lead.require(denied["date"]>last_sale and total//10 < debit and total >= debit, "denial reason")
                for field, value in dict(free=total,settled=total,required=debit,limit=total//10).items():
                    same(value,int(denied[field]),f"refusal {field}")
                    counts["denial_fields"] += 1
            budget.append(dict(window=w, cost=c, settled=total, last_sale=last_sale,
                               first_refusal=refused[0]["date"], last_refusal=refused[-1]["date"],
                               refusal_count=len(refused), refusal_dates=len(set(d for d,_ in proposed)),
                               required=debit, limit=total//10, insufficient_capital=10*debit-total))
    return dict(**counts, stopped=budget)


def verify():
    for name, value in json.loads((HERE/"Program.json").read_bytes())["sha256"].items():
        same(value,lead.digest(HERE/name),f"changed source {name}")
    lead.write_or_check(lead.run())
    pairs = table("Pairs.csv")
    bars = {n: {r["date"]:{k:Decimal(r[k]) for k in ("open","close","high","low")}
                for r in lead.rows(path)} for n,path in lead.price_paths().items()}
    checked = comparison(pairs,table("Shifts.csv"))
    clocks = check_clocks(pairs,bars)
    exposure_result = exposure(bars)
    files = [Path(__file__).resolve(), HERE/"Program.json",HERE/"Receipt.json",
             *(SOURCE/f for f in ("Accounts.json","Daily.csv","Decisions.csv","Declined.csv")),
             *(CRITIC/f for f in ("Check.json","Clock.json","Results.csv","Clock.csv","Verified.json"))]
    return dict(rotations=checked, clocks=clocks, accounting=exposure_result,
                sha256={f"{p.parent.name}/{p.name}":lead.digest(p) for p in files})


if __name__ == "__main__":
    verification = verify()
    lead.write_or_check({"Verification.json":lead.json_bytes(verification)}, "--write" in sys.argv)
    print(json.dumps(verification,indent=2))
