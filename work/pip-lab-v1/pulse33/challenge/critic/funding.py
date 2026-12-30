"""Post-stop challenge from the sealed independent replay. No additional data."""
from decimal import Decimal as D, localcontext
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
PINS = {
    "../return/Plan.md": "ea980becc952f463a442f6d09b63c3fdc6ba1cf2a2f46e665a4dac3fb0af65b4",
    "../return/ProxyPlan.md": "0d82a2f7ccd0a98449064304986a85bf9e9875314eaf7910328620156ac23a92",
    "Independent.json": "3cce9c9ff86bdd3caff25a6ebd6772ae42770572293641c98c76bd7808cfff67",
    "replay.py": "308074c342f319c0b0fbc8495d69842654b05852db5208046703cf0c35e52528",
}


def need(condition, label):
    if not condition:
        raise ValueError(label)


def show(value, precision=2):
    factor = 10**precision
    rounded = round(F(value)*factor)
    n, m = divmod(abs(rounded), factor)
    return ("-" if rounded < 0 else "") + f"{n}.{m:0{precision}d}"


def annual(total_ratio, months):
    with localcontext() as ctx:
        ctx.prec = 90
        ratio = D(total_ratio.numerator)/D(total_ratio.denominator)
        result = show((ratio**(D(12)/months)-1)*100, 8)
    middle = 1 + F(result)/100
    half = F(1, 2*10**10)
    need((middle-half)**months < total_ratio**12 < (middle+half)**months, "annual rounding")
    return result


def slices(cents):
    need(type(cents) is int and cents >= 0, "whole surplus cents")
    offers = [cents*w//100 for w in (40,40,10,10)]
    eligible = [n for n in offers if n >= 1000]
    need(sum(offers) <= cents and sum(eligible) <= cents, "over-commitment")
    return {"slices_cents": offers, "count":len(eligible), "uncommitted_cents": cents-sum(eligible)}


def thresholds():
    starts = {}
    for amount in range(10001):
        n = slices(amount)["count"]
        starts.setdefault(n, amount)
        need(n == 2*int(amount >= 2500)+2*int(amount >= 10000), "threshold")
    need(starts == {0:0,2:2500,4:10000}, "threshold set")
    return {show(F(n,100)): slices(n) for n in (0,2499,2500,2501,9999,10000,10001)}


def paths():
    for name, seal in PINS.items():
        need(sha256((HERE/name).read_bytes()).hexdigest() == seal, name)
    data = json.loads((HERE/"Independent.json").read_bytes())
    methods = runpy.run_path(str(HERE/"replay.py"))
    tape = methods["archive"]()
    namespace = methods["account"].__globals__
    settle, order = methods["settle"], methods["order"]
    observed = {}

    def capture_order(units, price, cost, asset, support, volume_day):
        nonlocal fees, debits, sales
        gross, fee = order(units, price, cost, asset, support, volume_day)
        # The sealed three monthly policies buy a given asset once and then sell it.
        if asset in opened:
            need(opened.pop(asset) == units, "position size")
            sales += gross-fee
        else:
            opened[asset] = units
            debits += gross+fee
        fees += fee
        return gross, fee

    def capture_settle(start, cash, core, peak, policy):
        nonlocal total_locked
        lock, high, stop = settle(start, cash, core, peak, policy)
        need(not opened and start+sales-debits == cash, "unsettled balance")
        need(core == total_locked and lock >= core, "locked amount")
        total_locked += lock-core
        label = row["ledger"][len(items)][0]
        need(show(fees) == row["ledger"][len(items)][4], "fees")
        items.append((label, cash, lock, high, fees, debits, sales))
        return lock, high, stop

    namespace["settle"], namespace["order"] = capture_settle, capture_order
    try:
        for row in data["cases"]:
            if row["policy"] not in ("Guard","Monthly","Lock"):
                continue
            key = tuple(row[k] for k in ("start","budget_usd","cost","policy"))
            fees = debits = sales = total_locked = F(0)
            opened, items = {}, []
            need(methods["account"](tape,*key) == row, "prior evidence")
            need(show(debits) == row["buy_debits_usd"] and show(sales) == row["net_sales_usd"]
                 and show(total_locked) == row["core_usd"], "ledger totals")
            observed[key] = items, row["stop_month"]
    finally:
        namespace["settle"], namespace["order"] = settle, order
    need(len(observed) == 24, "policy population")
    return tape[0], observed


def summary(starting, items):
    _, cash, lock, _, fees, debits, sales = items[-1]
    return {"months": len(items), "cash": show(cash), "core": show(lock), "net": show(cash-starting),
            "return_pct": show((cash/starting-1)*100,8), "annual_pct": annual(cash/starting,len(items)),
            "fees": show(fees), "buy_debits": show(debits), "net_sales": show(sales)}


def recovery(items, index, initial):
    days, q, locks, high, fees, _, _ = zip(*items)
    peak = high[index]
    trough = max(range(len(q)), key=lambda i: 1-q[i]/high[i])
    prior = next((i for i in range(trough+1) if q[i]==high[trough]),None)
    regained = next((i for i in range(trough+1,len(q)) if q[i]>=high[trough]),None)
    ret = {"first_stop": days[index], "balance": show(q[index]),
           "stop_vs_principal": show(q[index]-initial), "stop_vs_prior_high": show(q[index]-peak),
           "prior_high": show(peak), "core_at_stop": show(locks[index]),
           "full_path_max_drawdown": {"peak":days[prior] if prior is not None else "opening",
            "low":days[trough], "loss":show(q[trough]-high[trough]),
            "loss_pct":show(100*(1-q[trough]/high[trough]),8),
            "regain":days[regained] if regained is not None else None},
           "full_path_worst_vs_principal": show(min(q)-initial),
           "full_path_worst_month_vs_principal": days[q.index(min(q))],
           "final_minus_stopped": show(q[-1]-q[index])}
    for name, level in (("principal", initial), ("previous_peak", peak)):
        end = next(i for i in range(index+1,len(q)) if q[i] >= level)
        span = range(index+1,end+1)
        worst = min(span,key=lambda i:q[i]-q[i-1])
        need(all(q[i] < level for i in range(index,end)), "not first recovery")
        ret[name] = {"month": days[end], "months_after":end-index, "cash":show(q[end]),
            "net_above_level": show(q[end]-level), "gain_since_stop":show(q[end]-q[index]),
            "lock_change":show(locks[end]-locks[index]), "fees_since_stop":show(fees[end]-fees[index]),
            "worst_post_stop_month": days[worst], "worst_monthly_change": show(q[worst]-q[worst-1]),
            "lowest_post_stop_change_from_stop": show(min(q[i]-q[index] for i in span))}
    return ret


def verify():
    calendar, records = paths()
    grid = thresholds()
    cases = []
    for key, (guard, stop) in records.items():
        if key[-1] != "Guard":
            continue
        start, amount, cost = key[:-1]
        monthly = records[key[:-1]+("Monthly",)][0]
        lock = records[key[:-1]+("Lock",)][0]
        case = {"start":start, "budget":amount, "cost":cost, "first_stop":stop,
                "guard":summary(amount,guard), "monthly":summary(amount,monthly),
                "guard_minus_monthly": show(guard[-1][1]-monthly[-1][1]),
                "guard_fees_minus_monthly": show(guard[-1][4]-monthly[-1][4])}
        if stop:
            i = next(j for j,r in enumerate(guard) if r[0] == stop)
            need(lock[:i+1] == guard[:i+1] and all(r[1:]==guard[i][1:] for r in guard[i:]), "retirement")
            c = next(j for j,r in enumerate(calendar) if r[0] == stop)
            core = guard[i][2]
            case["recovery"] = recovery(lock,i,amount)
            case["window"] = {"settlement_by_us_session":str(calendar[c+1][1]),
                "first_day":calendar[c+2][0]+"-01","last_day":str(calendar[c+13][3]),
                "next_fifth_us_session":str(calendar[c+14][1]),
                "strict_earned_unknown":None, "strict_credited_usd":"0.00","zero_interest_usd":"0.00"}
            case["hurdles"] = {str(dollars):{"exact_pct": str(100*dollars/core),
                "pct":show(100*dollars/core,10)} for dollars in (25,100)}
        else:
            need(guard == lock, "non-retires")
        cases.append(case)
    need(len(cases)==8 and sum(c["first_stop"] is not None for c in cases)==2,"stop population")
    return {"research_only":True, "orders":0, "new_prices":0, "monthly_rows_checked":
            sum(len(rows) for rows,_ in records.values()), "allocation_grid":grid, "cases":cases}


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
