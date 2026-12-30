"""Descriptive sensitivity across overlapping historical windows. See ChallengePlan.md."""
from decimal import Decimal as D, ROUND_CEILING
from hashlib import sha256
import json
from stock import sell_down
from study import CAP, NEED, CASES, ROOT, prices, month_ends, money, dump, mult, events, factors


def fund(start, n, cost):
    net = CAP * (1-cost) / (1+cost)
    amount, minimum, full = D(0), None, 0
    fail = breach = None
    for d in month_ends(start, n):
        net *= factors["NVDY"][d[:7]]
        payment = min(NEED, net)
        amount += payment
        net -= payment
        full += int(payment == NEED)
        if payment < NEED and fail is None:
            fail = d[:7]
        if net < CAP and breach is None:
            breach = d[:7]
        minimum = min((net, d[:7]), minimum) if minimum is not None else (net, d[:7])
    return dict(full_checks=full, paid=money(amount), first_miss=fail, remaining=money(net),
                first_below_40k=breach, lowest=money(minimum[0]), lowest_month=minimum[1], pending=0)


def downside(start, n, cost, tag, deduction=D(".25")):
    """Positive gain friction only, distinct from dividend-only stress."""
    basis = prices["NVDA", start][0] * (1+cost)
    qty = int(CAP // basis)
    spare = CAP - qty * basis
    pending = {}
    out = D(0)
    prev = start
    full = 0
    low = fail = breach = None
    rows = []
    for t in month_ends(start, n):
        for rec, (_, pay, gross) in events["NVDA"].items():
            if prev < rec <= t:
                pending[pay] = qty * mult("NVDA", prev, rec) * gross * (1-deduction)
        dividend = sum((pending.pop(d) for d in list(pending) if d<=t),D(0))
        spare += dividend
        factor = mult("NVDA", prev, t)
        qty = int(qty * factor)
        basis /= factor
        px = prices["NVDA", t][0]
        gain = max(D(0), px * (1-cost) - basis)
        per_unit = px * (1-cost) - gain * deduction
        desired = max(D(0), NEED - spare)
        sold = min(qty, int((desired / per_unit).to_integral_value(rounding=ROUND_CEILING)))
        spare += sold * per_unit
        qty -= sold
        payment = min(spare, NEED)
        spare -= payment
        net = spare + qty * per_unit
        out += payment
        full += int(payment == NEED)
        if payment < NEED and fail is None:
            fail = t[:7]
        if net < CAP and breach is None:
            breach = t[:7]
        low = min((net, t[:7]), low) if low is not None else (net, t[:7])
        rows.append(dict(scenario=tag, entry=start, horizon=n, month=t[:7], basis=money(basis,6),
            mark=money(px), units_sold=sold, units_left=qty, cash=money(spare,6), paid_dividend=money(dividend,6),
            sale_gain_haircut=money(sold*gain*deduction,6), terminal_gain_haircut=money(qty*gain*deduction,6),
            paid=money(payment), remaining=money(net)))
        prev = t
    return dict(full_checks=full, paid=money(out), first_miss=fail, remaining=money(net),
                first_below_40k=breach, lowest=money(low[0]), lowest_month=low[1],
                pending=money(sum(pending.values()))), rows


def main():
    origin="2023-10-31"
    starts=[origin, *month_ends(origin,24)]
    endpoints, stress_rows = [], []
    check_fields = ["full_checks","paid","first_miss","remaining","first_below_40k","lowest","lowest_month","pending"]
    for n in (12,16):
        for i, start in enumerate(starts[:-n]):
            for case, (cost, cut) in CASES.items():
                if cut:
                    continue
                values = {}
                for f in (False,True):
                    raw, _ = sell_down(start,n,cost,D(0),f,D(0),case)
                    assert raw["missing_month"] is None
                    values["NVDA_fractions" if f else "NVDA_whole"] = raw["checkpoints"][str(n)]
                values["NVDY_reinvested"] = fund(start,n,cost)
                no_deduct, _ = downside(start,n,cost,case,D(0))
                assert all(no_deduct[k] == values["NVDA_whole"][k] for k in check_fields)
                if cost:
                    values["NVDA_gain_stress"], extra = downside(start,n,cost,case)
                    stress_rows.extend(extra)
                for model, result in values.items():
                    paid_all = result["full_checks"] == n
                    endpoints.append(dict(model=model, scenario=case, horizon=n, entry=start, end=starts[i+n],
                        **{k:result[k] for k in check_fields}, end_40k_and_paid=paid_all and result["remaining"]>=40000,
                        every_40k_and_paid=paid_all and result["first_below_40k"] is None))
    output = []
    for model, case, n in sorted({(r["model"],r["scenario"],r["horizon"]) for r in endpoints}):
        obs = [r for r in endpoints if (r["model"],r["scenario"],r["horizon"]) == (model,case,n)]
        assert len(obs) == 25-n
        all_months = [r["entry"] for r in obs if r["every_40k_and_paid"]]
        output.append(dict(model=model, scenario=case, horizon=n, windows=len(obs),
            all_checks=sum(r["full_checks"]==n for r in obs), checks_plus_terminal=sum(r["end_40k_and_paid"] for r in obs),
            checks_plus_each_month=len(all_months), entries=all_months))
    dump("Starts.csv",endpoints)
    dump("GainStress.csv",stress_rows)
    names = ["ChallengePlan.md","challenge.py","study.py","stock.py","Summary.json","Stock.json"]
    summary = dict(overlapping=True, independent_trials=False, post_observation=True, trading_authority=False,
                   hashes={n:sha256((ROOT/n).read_bytes()).hexdigest() for n in names}, aggregate=output)
    (ROOT/"Challenge.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="utf-8")
    print(len(endpoints), "window sensitivities and", len(stress_rows),"gain-stress ledger rows")


if __name__=="__main__":
    main()
