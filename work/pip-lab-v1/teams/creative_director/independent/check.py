"""Local PIP-269 arithmetic from inputs only. No dependency on director code."""
from fractions import Fraction as F
from math import floor, ceil
from pathlib import Path
import hashlib
import json
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
NAMES = ("license", "tenders", "earnin", "recovery", "market")
WAGE, TARGET = 40, 4000


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), parse_float=F, parse_int=F)


def norm(val):
    if isinstance(val, F):
        return int(val) if val.denominator == 1 else round(float(val), 6)
    if isinstance(val, dict):
        return {k: norm(v) for k, v in val.items()}
    if isinstance(val, list):
        return [norm(v) for v in val]
    return val


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def path_for(name, p, test, benchmark=None):
    assert p["frequency"] in {"once", "monthly"}
    assert 0 <= p["fee_rate"] < 1 and 0 <= p["churn_rate"] <= 1
    assert p["lag_months"].denominator == 1
    once = p["frequency"] == "once"
    local, shock, none = test == "integer", test == "stress", test == "none"
    loss = 1 if once else min(1, p["churn_rate"] * (2 if shock or local else 1))
    lag = int(p["lag_months"]) + int(shock or local)
    price = p["price"] * (F(4, 5) if shock else 1)
    rate = p["new_per_month"] * (F(1, 2) if shock or local else 1)
    delay = [F(0)] * lag
    start_cash = -p["setup_cash"]
    start_net = start_cash - WAGE * p["setup_hours"]
    low_cash, low_net = start_cash, start_net
    closed_cash, closed_net = start_cash, start_net
    buyers, churn_carry, prev_success, batches = F(0), F(0), 0, 0
    missed_fee = (3000 if name == "recovery" else price) * (1-p["fee_rate"])
    ledger = []
    for t in range(1, 17):
        churn_carry += buyers * loss
        gone = floor(churn_carry) if local else churn_carry
        churn_carry -= gone
        buyers -= gone
        trials = (floor(rate*t) - floor(rate*(t-1))) if local else rate
        seats = 0 if none else min(trials, p["cap_active"] - buyers)
        buyers += seats
        assert 0 <= buyers <= p["cap_active"]
        effort = benchmark[t-1]["new"] if local else seats * (F(3, 2) if shock else 1)
        cash_cost = p["fixed_cash"] + p["cac_cash"] * effort + p["variable_cash"] * buyers
        hours = p["fixed_hours"] + p["cac_hours"] * effort + p["fulfillment_hours"] * buyers
        gross = buyers * price
        if name == "recovery" and local:
            assert price == 900
            batches += seats
            wins = floor(F(3, 10)*batches)
            gross = (wins-prev_success) * 3000
            prev_success = wins
        delay.append(gross)
        collected = delay.pop(0)
        proceeds = collected * (1-p["fee_rate"])
        if test == "nonpayment":
            cut = min(missed_fee, proceeds)
            proceeds -= cut
            if once:
                missed_fee -= cut
        low_cash = min(low_cash, start_cash - cash_cost)
        low_net = min(low_net, start_net - cash_cost - hours*WAGE)
        cash = proceeds - cash_cost
        net = cash - WAGE * hours
        start_cash += cash
        start_net += net
        closed_cash, closed_net = min(closed_cash,start_cash), min(closed_net,start_net)
        ledger.append(dict(month=t, active=buyers, new=seats, hours=hours, accrued=gross, received=collected,
                           proceeds=proceeds, costs=cash_cost, cash=cash, net=net,
                           running_cash=start_cash, running_net=start_net,
                           pending=sum(delay)*(1-p["fee_rate"])))
    series = [r["net"] for r in ledger]
    return dict(months=ledger, y1=ledger[11]["running_net"], total=start_net,
                y1_cash=ledger[11]["running_cash"], total_cash=start_cash,
                later_avg=sum(series[-4:])/4, min_month=min(series),
                count_target=sum(v >= TARGET for v in series), count_loss=sum(v<0 for v in series),
                first_target=next((m+1 for m,v in enumerate(series) if v>=TARGET),None),
                max_hours=max(r["hours"] for r in ledger), unpaid=ledger[-1]["pending"],
                funding_cash=-closed_cash, funding_labor=-closed_net,
                prefund_cash=-low_cash, prefund_labor=-low_net)


def limits(p, base):
    replace = F(1) if p["frequency"] == "once" else p["churn_rate"]
    hours = p["fulfillment_hours"]+replace*p["cac_hours"]
    costs = p["variable_cash"]+replace*p["cac_cash"]+WAGE*hours
    fixed = p["fixed_cash"]+WAGE*p["fixed_hours"]
    setup = p["setup_cash"]+WAGE*p["setup_hours"]
    retain = 1-p["fee_rate"]
    contribution = p["price"]*retain - costs
    sustainable = floor(min(p["cap_active"], p["new_per_month"]/replace if replace else p["cap_active"],
                      max(0,80-p["fixed_hours"])/hours if hours else p["cap_active"]))
    utilization = max(1, floor(F(3,4)*sustainable)) if sustainable else 0
    needed = ceil((TARGET+fixed)/contribution) if contribution>0 else None
    including = ceil((TARGET+fixed+setup/12)/contribution) if contribution>0 else None
    def price_at(n):
        return ((TARGET+fixed)/n+costs)/retain if n else None
    wasted = sum(row["new"] for row in base["months"][:3])
    cash90 = p["setup_cash"] + 3*p["fixed_cash"] + wasted*p["cac_cash"]
    hours90 = p["setup_hours"] + 3*p["fixed_hours"] + wasted*p["cac_hours"]
    return dict(unit_contribution=contribution, required_no_setup=needed,
                required_setup12=including, sustainable_ceiling=sustainable,
                target_price_ceiling=price_at(sustainable), three_quarter_units=utilization,
                target_price_thin=price_at(utilization),
                mature_ceiling_net=contribution*sustainable-fixed,
                zero_wins90_cash_cost=cash90, zero_wins90_hours=hours90,
                zero_wins90_economic_cost=cash90+hours90*WAGE)


def study(name):
    path = BASE / name / "Model.json"
    p = read(path)
    base = path_for(name,p,"base")
    cases = {s: path_for(name,p,s,base["months"]) for s in ("integer","nonpayment","stress","none")}
    assert cases["nonpayment"]["total"] <= base["total"]
    for case in [base, *cases.values()]:
        assert case["total"] == case["y1"] + 4*case["later_avg"]
        assert case["prefund_cash"] >= case["funding_cash"]
    return dict(input_sha256=digest(path), limits=limits(p,base), base=base, **cases)


if __name__ == "__main__":
    assert sys.version_info[:2] == (3,12)
    results = {name:study(name) for name in NAMES if (BASE/name/"Model.json").exists()}
    for name, data in results.items():
        print(name, norm(data["limits"]))
        for case in ("base","integer","nonpayment","stress"):
            print(case,norm({k:data[case][k] for k in ("y1","total","later_avg","count_target","prefund_cash","prefund_labor")}))
    if set(results)==set(NAMES):
        (HERE/"Independent.json").write_text(json.dumps(norm(results),indent=2)+"\n",encoding="utf-8")
