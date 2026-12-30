"""PIP-130 article extension. Local locked evidence and decimal arithmetic only."""
import csv
import datetime as dt
from decimal import Decimal as D, getcontext
from hashlib import sha256
import importlib.util
import io
import json
from pathlib import Path
import sys

getcontext().prec = 46
HERE = Path(__file__).resolve().parent
DAY = dt.date.fromisoformat
TICKERS = ("SNDK", "WDC", "MU")
START = "2025-12-31"
ENDS = ("2026-01-30", "2026-02-27", "2026-03-31", "2026-04-30", "2026-05-29", "2026-06-30")
EXIT = ENDS[-1]
DELAYS = ("2026-01-02", "2026-01-07")
RATES = {"standard": D("0.0005"), "higher": D("0.002")}
METHODS = ("reinvested", "paid", "price")
BANK, CENT = D(40000), D("0.01")
OLD = "../company_price_source/"
def require(ok, message):
    if not ok:
        raise ValueError(message)

def as_money(x):
    return format(x, ".2f")

def fmt(x):
    return format(x, ".8f")

def digest(b):
    return sha256(b).hexdigest()

def datafile(name):
    with (HERE / name).open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))

def lock_check():
    require(sys.version_info[:2] == (3,12), "Run under Python 3.12")
    last = None
    for name in ["Freeze.json","SelectionLock.json","ScoreLock.json"]:
        lock = json.loads((HERE/name).read_text())
        when = dt.datetime.fromisoformat(lock["UTC"])
        require(last is None or last < when, "Lock order")
        for file, value in lock["SHA256"].items():
            require(digest((HERE/file).read_bytes()) == value, "Changed input " + file)
        last = when

def validate_selection(sel, log):
    require(len(sel) == 5 and tuple(x["ticker"] for x in sel) == TICKERS+("STX","HOOD"), "Original five required")
    require([x["rank"] for x in sel] == list("12345"), "Rank order")
    require([x["ytd_price_pct"] for x in sel] == "594 303 238 232 217".split(), "Printed percentages")
    require(len(set(x["publication_utc"] for x in sel)) == 1, "One source required")
    date = dt.datetime.fromisoformat(sel[0]["publication_utc"]).date()
    require(DAY("2025-12-01") <= date <= DAY("2025-12-29") < DAY(START), "Publication window")
    require(len(log) == 26 and [int(x["position"]) for x in log] == list(range(1,27)), "Incomplete search")
    require([x["url"] for x in log if x["decision"].startswith("ACCEPT")] == [log[-1]["url"]], "First match")
    require(all(x["source"] == log[-1]["url"] for x in sel), "Source failure")

def market_data():
    spec = importlib.util.spec_from_file_location("calendar_source", HERE/"../../multi_asset/source.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    sessions = [s for s in module.session_set() if START <= s <= EXIT]
    require(tuple(max(s for s in sessions if s[:7] == month[:7]) for month in (START,)+ENDS) == (START,)+ENDS, "Close date schedule")
    require((sessions[1],sessions[4]) == DELAYS, "Delay timing")
    return sessions

def fund_prices(rows):
    mapping, exceptions, confirmed = {}, [], set()
    require(len(rows) == 9,"Missing fund report")
    for row in rows:
        day = row["session"]
        d = DAY(row["reported"])
        require((d+dt.timedelta(days=1)).day == 1,"Expected calendar end")
        while d.weekday() >= 5:
            d -= dt.timedelta(days=1)
        require(d.isoformat() == day and day in (START,)+ENDS, "Wrong date")
        for ticker in TICKERS:
            n, v = D(row[ticker+"_units"]), D(row[ticker+"_USD"])
            require(n > 0 and v > 0, "Nonpositive valuation")
            px = (v/n).quantize(CENT)
            key = (day,ticker)
            require(mapping.setdefault(key,px) == px, "Conflicting fund evidence")
            delta = v - n*px
            if abs(delta) <= D(".50"):
                confirmed.add(key)
            else:
                exceptions.append(dict(fund=row["fund"], ticker=ticker, session=day, residual=as_money(delta)))
    require(len(confirmed) == 21 and set(mapping) == confirmed, "Unconfirmed stock-date")
    return mapping, exceptions

def dividends(rows, sessions):
    require([(x["ticker"],x["ex"]) for x in rows] == [
        ("MU","2025-12-29"), ("WDC","2026-03-05"), ("MU","2026-03-30"),
        ("WDC","2026-06-05"), ("MU","2026-07-06")], "Missing or replaced dividend")
    events = {t:[] for t in TICKERS}
    for x in rows:
        ex, pay, amt = x["ex"], x["pay"], D(x["amount"])
        require(DAY(ex) <= DAY(pay) and amt > 0, "Impossible distribution")
        if START < ex <= EXIT:
            require(ex in sessions and D(x["ex_close"]) > amt, "Ex date or price")
            events[x["ticker"]].append((ex, pay, amt, D(x["ex_close"])))
    return events

def opening(budget,rate):
    invested = (budget-1)/(1+rate)
    return invested if invested >= 25 else D(0)

def ticket(prices,events,ticker,rate,method,start,end,budget):
    require(start < end and method in METHODS, "Lot inputs")
    invested = opening(budget,rate)
    require(invested > 0, "Subminimum active order")
    shares = initial = invested / prices[start,ticker]
    paid = owed = D(0)
    for ex,pay,amt,price in events[ticker]:
        if start < ex <= end:
            distribution = shares * amt
            if method == "reinvested":
                shares += distribution/price
            elif method == "paid":
                if pay <= end:
                    paid += distribution
                else:
                    owed += distribution
    gross = shares * prices[end,ticker]
    cost_buy, cost_sell = budget-invested, 1+rate*gross
    liquid = gross-cost_sell+paid
    return dict(invested=invested,initial_units=initial,final_units=shares,paid=paid,
                pending_excluded=owed,gross_sale=gross,buy_fee=cost_buy,sale_fee=cost_sell,
                ending=liquid,profit=liquid-budget)

def earlier_comparison(rate, cost, day):
    members = [x for x in datafile(OLD+"EndpointChecks.csv") if x["start"] == day and x["end"] == EXIT]
    require(len(members) == 5 and {x["ticker"] for x in members} == {"MU","NEM","GE","CVS","INTC"}, "Peer membership")
    require(all(x["status"] == "close" for x in members),"Unpriced peer")
    raw = sum(opening(BANK/5,rate)*(1+D(x["market_price_pct"])/100)*(1-rate)-1 for x in members)
    peer = next(x for x in datafile(OLD+"Repriced.csv") if x["start"]=="2026-01" and x["cost"]==("stress" if cost=="higher" else cost))
    adjusted = D(peer["baseline" if day==DELAYS[0] else "fresh_delayed_40000"])
    if day == DELAYS[0]:
        require(as_money(raw)==as_money(D(peer["incoming_price"])), "Prior study reconciliation")
    return adjusted,raw

def serialize(table):
    mem = io.StringIO(newline="")
    writer = csv.DictWriter(mem,fieldnames=list(table[0]),lineterminator="\n")
    writer.writeheader()
    writer.writerows(table)
    return mem.getvalue().encode("utf-8")

def encode(val):
    return (json.dumps(val, indent=2, sort_keys=True, ensure_ascii=True, allow_nan=False)+"\n").encode("ascii")

def calculations():
    lock_check()
    validate_selection(datafile("Selection.csv"),datafile("Search.csv"))
    sessions = market_data()
    prices, exceptions = fund_prices(datafile("Funds.csv"))
    events = dividends(datafile("Dividends.csv"),sessions)
    delays = datafile("Delay.csv")
    require(tuple(x["session"] for x in delays)==DELAYS,"Delayed entry")
    for x in delays:
        for t in TICKERS:
            require(D(x[t]) > 0, "Missing delayed price")
            prices[x["session"],t]=D(x[t])
    index = {x["session"]:1+D(x["SP500_TR_ytd_pct"])/100 for x in datafile("Index.csv")}
    require(tuple(index)==ENDS and all(v>0 for v in index.values()), "Benchmark coverage")
    summary = dict(research="Fresh $40000, January-June 2026. Retrospective.", common_start=START, exit=EXIT,
                   elapsed_months=6, annual_outcome=None, sixteen_month_outcome=None, actual_trades=0,
                   carry_from_2016=None, primary_positions=3, priced_primary_exits=3, missing_primary_exits=0,
                   coverage=dict(US_sessions_including_entry=len(sessions), month_end_marks=21, delay_marks=6,
                   ex_date_marks=3,eligible_dividends=sum(map(len,events.values())),fund_rounding_flags=exceptions),
                   accounts={},index={})
    positions, months, stress, later, impact = [],[],[],[],[]
    for cost,rate in RATES.items():
        require(opening(D(8),rate) == opening(D(8)/3,rate) == 0, "Small-account check")
        summary["accounts"][cost] = {}
        summary["index"][cost] = {s:as_money(opening(BANK,rate)*factor*(1-rate)-1) for s,factor in index.items()}
        for method in METHODS:
            def lots(start,end):
                return {t:ticket(prices,events,t,rate,method,start,end,BANK/3) for t in TICKERS}
            prior = BANK
            changes, path = [], {}
            for end in ENDS:
                bucket = lots(START,end)
                total = sum(x["ending"] for x in bucket.values())
                paid = sum(x["paid"] for x in bucket.values())
                due = sum(x["pending_excluded"] for x in bucket.values())
                changes.append(total-prior)
                path[end] = dict(ending=as_money(total), gain=as_money(total-prior),paid_cash=as_money(paid),
                                 unpaid_excluded=as_money(due))
                months.append(dict(cost=cost,method=method,session=end,**path[end],
                    index_ending=summary["index"][cost][end], **{t+"_net":as_money(bucket[t]["ending"]) for t in TICKERS}))
                prior = total
            gain = total - BANK
            require(abs(gain - sum(changes)) < D("1e-30"), "Monthly telescoping")
            leave = {t:as_money(total-bucket[t]["profit"]) for t in TICKERS}
            alone = {t:as_money(BANK+bucket[t]["profit"]) for t in TICKERS}
            by_name = {t:as_money(bucket[t]["profit"]) for t in TICKERS}
            fees = sum(x["buy_fee"]+x["sale_fee"] for x in bucket.values())
            for t,x in bucket.items():
                require(abs(x["gross_sale"]-x["invested"]+x["paid"]-x["buy_fee"]-x["sale_fee"]-x["profit"]) < D("1e-30"),"Fee identity")
                positions.append(dict(cost=cost,method=method,ticker=t,budget=fmt(BANK/3),
                          **{k:fmt(v) if k.endswith("units") else as_money(v) for k,v in x.items()},
                          gain_share_pct=fmt(100*x["profit"]/gain)))
            delayed = {}
            for begin in (START,)+DELAYS:
                current = lots(begin,EXIT)
                endvalue = sum(x["ending"] for x in current.values())
                delayed[begin] = as_money(endvalue)
                if begin != START:
                    adj, raw = earlier_comparison(rate,cost,begin)
                    later.append(dict(cost=cost,start=begin,method=method,article=as_money(endvalue),
                        five_adjusted=as_money(adj) if method=="reinvested" else "",
                        five_price_only=as_money(raw) if method=="price" else "",
                        five_price_gap=as_money(endvalue-raw) if method=="price" else ""))
                for t,x in current.items():
                    stress.append(dict(cost=cost,method=method,start=begin,ticker=t,
                         all_three=as_money(endvalue),leave_named_third_idle=as_money(endvalue-x["profit"]),
                         leave_other_two_idle=as_money(BANK+x["profit"])))
            delayed.pop(START)
            common = sum(x["gross_sale"] for x in bucket.values())*(1-rate)
            reductions = {str(h):fmt(100*(total-h)/common) if total>=h else None for h in [64000,88000]}
            for pct in [10,25,50,60,65,75]:
                value = total-common*D(pct)/100
                impact.append(dict(cost=cost,method=method,terminal_reduction_pct=pct,ending=as_money(value),
                                  reached_64000=value>=64000,reached_88000=value>=88000))
            summary["accounts"][cost][method] = dict(
                ending=as_money(total),profit=as_money(gain),gain_percent=fmt(100*gain/BANK),paid_dividends_in_cash=as_money(paid),
                arithmetic_gain_per_month=as_money(gain/6),combined_expenses=as_money(fees),
                above_24000_gain_by=as_money(gain-24000),above_48000_gain_by=as_money(gain-48000),
                months_at_least_4000=sum(x>=4000 for x in changes),loss_months=sum(x<0 for x in changes),
                worst_month=ENDS[changes.index(min(changes))],worst_gain=as_money(min(changes)),
                q2_gain=as_money(sum(changes[3:])),q2_share_pct=fmt(100*sum(changes[3:])/gain),
                common_close_cut_pct_to_threshold=reductions,per_name_profit=by_name,
                leave_each_third_idle=leave,leave_other_two_idle=alone,months=path,delay=delayed,
                small_account_end="8.00",small_buys=0)
    return {"Summary.json":encode(summary),"Months.csv":serialize(months),"Positions.csv":serialize(positions),
            "Omissions.csv":serialize(stress),"Delays.csv":serialize(later),"Adverse.csv":serialize(impact)}

def replay(write=False):
    outputs = calculations()
    hashes = {k:digest(v) for k,v in outputs.items()}
    outputs["Receipt.json"] = encode(dict(score_lock_sha256=digest((HERE/"ScoreLock.json").read_bytes()),SHA256=hashes))
    for name,expected in outputs.items():
        if write and not (HERE/name).exists():
            with (HERE/name).open("xb") as fp:
                fp.write(expected)
        require((HERE/name).read_bytes() == expected, "Disagrees "+name)
    return json.loads(outputs["Summary.json"])

if __name__ == "__main__":
    replay(write=sys.argv[1:]==["--record"])
    print("Verified frozen inputs and all six outputs.")
