"""Independent ledger arithmetic and challenge for C50-SOL-1. Python 3.12."""
from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D, getcontext
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

getcontext().prec = 50
here = Path(__file__).resolve().parent
root = here.parent
one = D(1)
zero = D(0)
hour = timedelta(hours=1)
opening = D(8)
fixed = {'base': zero, 'stress': D('0.0002')}
rates = {'base': D('.001'), 'stress': D('.002')}
ceiling = D('.50')
floor = D('.42')
later = datetime(2026, 8, 1, tzinfo=timezone.utc)
finish = datetime(2026, 12, 1, tzinfo=timezone.utc)

def check(condition, *why):
    if not condition:
        raise ValueError(why)

def dec(x):
    x = D(str(x))
    check(x.is_finite(), 'nonfinite')
    return x

def stamp(when):
    dt = datetime.fromisoformat(when)
    check(dt.utcoffset() == timedelta(0), 'expected UTC', when)
    return dt

def rounded(x, tick, up):
    count, excess = divmod(x, tick)
    return (count + int(up and excess > 0)) * tick

def fill(raw_buy, raw_sale, quantity, tick, tier):
    rate, flat = rates[tier], fixed[tier]
    bought = rounded(raw_buy * (one + rate), tick, True)
    sold = rounded(raw_sale * (one - rate), tick, False)
    principal = quantity * bought
    gross = quantity * sold
    debit = principal * (one + rate) + flat
    credit = gross * (one - rate) - flat
    drag = (raw_sale - raw_buy) * quantity - (credit - debit)
    return bought, sold, debit, credit, drag

def summary(trades):
    debit = sum((r["debit"] for r in trades), zero)
    credit = sum((r["credit"] for r in trades), zero)
    drag = sum((r["drag"] for r in trades), zero)
    winners = [r for r in trades if r["credit"] > r["debit"]]
    best = min(winners, key=lambda r: (r["debit"] - r["credit"], r["sale"])) if winners else None
    gain = credit - debit
    removed = best["credit"] - best["debit"] if best else zero
    return dict(closed=len(trades), wins=len(winners), stops=sum(r["stop"] for r in trades),
                total_debit=debit, total_credit=credit, modeled_drag=drag, gain=gain,
                best_net=removed, best_entry=best["entry"].isoformat() if best else None,
                best_exit=best["sale"].isoformat() if best else None,
                gain_without_best=gain-removed)

def compare(candidate, active, passive):
    c, a, p = map(summary, (candidate, active, passive))
    check(not passive, "passive unexpectedly funded, revise review")
    hurdle = max(zero, a["gain"])
    selected = {r["entry"]: r for r in candidate}
    universe = {r["entry"]: r for r in active}
    common = selected.keys() & universe.keys()
    same = sum(all(selected[k][f]==universe[k][f] for f in ("quantity","sale","credit","debit")) for k in common)
    excluded = summary([r for k,r in universe.items() if k not in selected])
    matched_delta = summary([selected[k] for k in common])["gain"]-summary([universe[k] for k in common])["gain"]
    added = summary([r for k,r in selected.items() if k not in universe])["gain"]
    check(c["gain"] - a["gain"] == added + matched_delta - excluded["gain"], "attribution")
    return dict(candidate=c, active=a, holding_comparison=None, available_maximum=opening+hurdle, common=len(common), identical=same,
                active_only=excluded, common_gain_delta=matched_delta, candidate_only_gain=added,
                candidate_balance=opening+c["gain"], without_best_balance=opening+c["gain_without_best"],
                margin=c["gain"]-hurdle, margin_without_best=c["gain_without_best"]-hurdle,
                available_pass=c["gain_without_best"]>hurdle and c["gain"]>hurdle, complete_pass=False)

def bykey(name, *cols):
    with (root / name).open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    index = {tuple(row[c] for c in cols): row for row in rows}
    check(len(index) == len(rows), "duplicate key", name)
    return index

def verify(row, **fields):
    for key, expected in fields.items():
        found = row[key] if isinstance(expected, str) else dec(row[key])
        check(found == expected, row.get("decision", ""), key, found, expected)

def digest(path):
    return sha256(path.read_bytes()).hexdigest()

def load(name):
    return json.loads((root/name).read_text(encoding="utf-8-sig"))

def iso(dt):
    return dt.isoformat(timespec="minutes").replace("+00:00", "Z")

release = load("Release.json")
spec = {k: dec(v) for k,v in release["rules"].items()}
tick, step = spec["tick"], spec["step"]
check(dec(release["cap"]) == ceiling and dec(release["minimum"]) == floor and dec(release["stop"])==D(".85"), "terms")
for tier in rates:
    check(list(map(dec, release["costs"][tier])) == [rates[tier],fixed[tier]], "cost case")
decisions = bykey("Decisions.csv", "decision")
reviews = bykey("Reviews.csv", "tier","rule","decision")
ledger = bykey("Ledger.csv","tier","rule","decision")
start = datetime(2025, 8, 1, tzinfo=timezone.utc)
day = start + (7 - start.weekday()) % 7 * timedelta(days=1)
calendar, signals = [], {}
previous = None
while day < finish:
    key = iso(day)
    calendar.append((key,))
    d = decisions[key,]
    status = "warmup" if day - 169*hour < start else "horizon" if day+73*hour >= finish else "eligible"
    check(d["status"]==status, "calendar", key)
    if status == "eligible":
        s0,s1,b0,b1 = (dec(d[k]) for k in ("sol0","sol1","btc0","btc1"))
        check(min(s0,s1,b0,b1)>0 and (previous is None or previous==(s0,b0)), "weekly close continuity", key)
        previous = s1,b1
        sol_change = Fraction(s1-s0) / Fraction(s0)
        btc_change = Fraction(b1-b0) / Fraction(b0)
        signals[key] = btc_change < sol_change < 0
        verify(d,select=int(signals[key]))
    else:
        check(not any(d[k] for k in ("sol0","sol1","btc0","btc1","select")), "boundary", key)
    day += timedelta(days=7)
check(list(decisions)==calendar, "calendar mismatch")
first = next(iter(signals))

def lot(row, side, raw, cap, tier):
    rate, fee = rates[tier],fixed[tier]
    price = rounded(raw*(one+rate),tick,True)
    # Check that exactly one more lot would breach the all-in limit.
    units = dec(row[side+"_units"])
    principal = units*price
    debit = principal*(one+rate)+fee
    check(units%step==0 and spec["minimum"]<=units<=spec["maximum"], "invalid size")
    check(debit<=cap<(units+step)*price*(one+rate)+fee, "not maximal lot")
    stop_resale = rounded(price*D(".85")*(one-rate),tick,False)*units
    lower = max(spec["min_funds"],spec["quote_min"])
    check(lower<=principal<=spec["quote_max"] and lower<=stop_resale<=spec["quote_max"], "venue bounds")
    reason = "" if principal>=floor else "floor"
    vals = dict(raw=raw,price=price,units=units,principal=principal,debit=debit,why=reason)
    verify(row, **{side+"_"+k:v for k,v in vals.items()})
    return units, not reason

def complete(row, units, cash, cap, tier, date, rawbuy):
    rate, fee = rates[tier], fixed[tier]
    entry = stamp(date)+hour
    scheduled = entry+72*hour
    sold = stamp(row["exit"])
    check(entry<=sold<=scheduled<finish and (sold-entry)%hour==timedelta(0), "invalid exit")
    adjusted = rounded(rawbuy*(one+rate),tick,True)
    stop = adjusted*D(".85")
    prior = dec(row["prior_min_low"])
    check(prior>stop, "earlier stop indicated", date)
    reached = sold<scheduled
    exit_open = dec(row["exit_open"])
    if reached:
        check(zero<dec(row["stop_bar_low"])<=min(stop,exit_open), "missing stop touch")
        rawsale = min(stop,exit_open)
    else:
        check(row["stop_bar_low"]=="", "unscheduled low")
        rawsale = exit_open
    buy,sell,debit,credit,drag = fill(rawbuy,rawsale,units,tick,tier)
    check(cash>=debit and debit<=cap and min(rawsale,sell,credit)>0, "funding")
    check(max(spec["quote_min"],spec["min_funds"])<=sell*units<=spec["quote_max"],"sale bounds")
    gross = units*(rawsale-rawbuy)
    commission = rate*(buy+sell)*units
    verify(row, entry=iso(entry), scheduled=iso(scheduled), reason="stop" if reached else "time",
           cash_before=cash,cap=cap,rate=rate,fixed=fee,threshold=stop,raw_buy=rawbuy,
           raw_sell=rawsale,units=units,buy=buy,sell=sell,principal=units*buy,
           debit=debit,credit=credit,net=credit-debit,gross=gross,price_cost=gross-units*(sell-buy),
           commission=commission,fixed_total=2*fee,total_cost=drag,elapsed_to_exit_bar_h=(sold-entry)//hour,
           free_after_buy=cash-debit,settled=cash+credit-debit)
    return dict(entry=entry,sale=sold,quantity=units,debit=debit,credit=credit,drag=drag,stop=reached)

trades = {}
rebuilt = {}
seen, closed, assessed = set(), set(), set()
prices = {}
for tier in rates:
    for rule in ("monday","candidate","passive"):
        account = (tier,rule)
        cash = peak = opening
        drawdown = zero
        positions = trades[account] = []
        counts = Counter()
        for key,selected in signals.items():
            if rule == "passive" and key != first:
                continue
            idx = (tier,rule,key)
            seen.add(idx)
            r = reviews[idx]
            cap = min(ceiling,cash/10)
            verify(r,cash_before=cash, cap=cap,rate=rates[tier],fixed=fixed[tier])
            if rule=="candidate" and not selected:
                state = "skip_signal"
                check(not r["close_raw"] and not r["open_raw"],"unexpected quote")
            else:
                assessed.add((tier,rule=="passive",key))
                _,ok = lot(r,"close",dec(decisions[key,]["sol1"]),cap,tier)
                if not ok:
                    state = "reject_close"
                    check(not r["open_raw"],"unexpected opening")
                else:
                    raw = dec(r["open_raw"])
                    check(raw>0 and prices.setdefault(key,raw)==raw,"inconsistent opening")
                    units,ok = lot(r,"open",raw,cap,tier)
                    state = "settled" if ok else "reject_open"
            if state=="settled":
                closed.add(idx)
                record = complete(ledger[idx],units,cash,cap,tier,key,raw)
                check(not positions or positions[-1]["sale"]<record["entry"],"overlap")
                positions.append(record)
                cash += record["credit"]-record["debit"]
                peak = max(peak,cash)
                drawdown = max(drawdown,peak-cash)
            verify(r, status=state,settled=cash)
            counts[state]+=1
        s = summary(positions)
        last = summary([t for t in positions if t["entry"]>=later])
        rebuilt[account] = dict(scheduled=counts.total(),skipped=counts["skip_signal"],
            rejected_close=counts["reject_close"],rejected_open=counts["reject_open"],
            sales=s["closed"],stops=s["stops"],wins=s["wins"],missing_prices=0, open_lots=0,
            debit=s["total_debit"],credit=s["total_credit"],gross=s["gain"]+s["modeled_drag"],
            total_cost=s["modeled_drag"],net=s["gain"],cash=cash,largest_net_winner=s["best_net"],
            without_best=cash-s["best_net"],settled_drawdown=drawdown,later_entries=last["closed"],
            later_net=last["gain"],elapsed_to_exit_bars_h=sum((t["sale"]-t["entry"])//hour for t in positions))
check(seen==set(reviews) and closed==set(ledger),"unmatched reviews or sales")
out = {}
for tier in rates:
    c,a,p = (trades[tier,r] for r in ("candidate","monday","passive"))
    out[tier] = compare(c,a,p)
    out[tier]["later"] = summary([r for r in c if r["entry"]>=later])
    out[tier]["earlier"] = summary([r for r in c if r["entry"]<later])
    out[tier]["passive_first_principal"] = dec(reviews[tier,"passive",first]["close_principal"])
    out[tier]["passive_next_debit"] = (dec(reviews[tier,"passive",first]["close_units"])+step)*dec(reviews[tier,"passive",first]["close_price"])*(one+rates[tier])+fixed[tier]
# Compare only after recreating the individual accounts.
accounts = bykey("Accounts.csv","tier","rule")
months = bykey("SaleMonths.csv","tier","rule","month")
check(set(accounts)==set(rebuilt), "account coverage")
expected_months = set()
for acc,fields in rebuilt.items():
    verify(accounts[acc],**fields)
    for y,m in [(2025,n) for n in range(8,13)]+[(2026,n) for n in range(1,12)]:
        label = f"{y}-{m:02d}"
        group = summary([r for r in trades[acc] if r["sale"].strftime("%Y-%m")==label])
        expected_months.add((*acc,label))
        verify(months[*acc,label],sales=group["closed"],net=group["gain"],proceeds=group["total_credit"])
check(set(months)==expected_months,"month coverage")
result = load("Results.json")
check(result["release"]==digest(root/"Release.json"), "release mismatch")
names = ("Accounts.csv","Ledger.csv","Reviews.csv","SaleMonths.csv")
check(result["files"]=={name:digest(root/name) for name in names},"file mismatch")
check(result["historical_only"] and result["qualifying_sales"]==0 and len(assessed)==result["distinct_pricing_attempts"], "coverage")
for tier in rates:
    s = out[tier]
    flags = dict(beat_available_without_best=s["margin_without_best"]>0,
                 beat_cash=s["candidate"]["gain"]>0, beat_monday=s["candidate"]["gain"]>s["active"]["gain"],
                 beat_passive=None, complete_success=False, hundred_sales=s["candidate"]["closed"]>=100,
                 invested_passive=False)
    check(flags==result["conditions"][tier],"condition disagreement")
out["coverage"] = dict(eligible=len(signals),signal_count=sum(signals.values()),review_rows=len(seen),
    ledger_rows=len(closed),months=len(expected_months),accounts=len(accounts),
    distinct_candidate_entries=len({t["entry"] for tier in rates for t in trades[tier,"candidate"]}),
    distinct_all_entries=len({t["entry"] for ts in trades.values() for t in ts}),
    active_base_only=sorted(iso(t) for t in {x["entry"] for x in trades["base","monday"]}-{x["entry"] for x in trades["stress","monday"]}),
    active_stress_only=sorted(iso(t) for t in {x["entry"] for x in trades["stress","monday"]}-{x["entry"] for x in trades["base","monday"]}))
out["stress_minus_base"] = {f:out["stress"]["candidate"][f]-out["base"]["candidate"][f] for f in ("gain","modeled_drag","gain_without_best")}
out["stress_minus_base"]["gross"] = out["stress_minus_base"]["gain"]+out["stress_minus_base"]["modeled_drag"]
out["inputs"] = {name:digest(root/name) for name in (*names,"Release.json","Decisions.csv","Results.json","freeze/Freeze.md")}
out["audit_sha256"] = digest(Path(__file__))
out["limits"] = "Ledger-level review only. Source bars, stop timing within each hour, delivery and actual fills unverified. The sole passive attempt failed the size check."
receipt = here/"Check.json"
encoded = json.dumps(out,default=str,indent=2)+"\n"
if sys.argv[1:] == ["--refresh"]:
    receipt.write_text(encoded,encoding="utf-8")
else:
    check(len(sys.argv)==1,"expected no arguments or --refresh")
    check(receipt.read_text(encoding="utf-8")==encoded,"receipt mismatch")
print(json.dumps(out["coverage"]))
