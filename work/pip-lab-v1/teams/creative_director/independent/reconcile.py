"""Recreate the director's fields with the independent model and check tolerances."""
from check import HERE, BASE, NAMES, WAGE, TARGET, F, norm, read, study, digest
import json
import math


def scale(p, lim):
    n = lim["required_setup12"]
    d = lim["unit_contribution"]
    recovery = (p["setup_cash"]+p["setup_hours"]*WAGE)/12
    burden = recovery+p["fixed_cash"]+p["fixed_hours"]*WAGE
    repl = F(1) if p["frequency"]=="once" else p["churn_rate"]
    hrs = p["fixed_hours"] + n*(p["fulfillment_hours"]+repl*p["cac_hours"])
    cap = p["cap_active"]
    per = p["price"]*(1-p["fee_rate"])
    scale = dict(replacement=repl, unit_contribution=d, monthly_burden_including_setup=burden,
                 stated_cap=cap, max_economic_surplus_at_cap=d*cap-burden, required_active=n,
                 required_new_monthly=n*repl, hours_at_target=hrs, target_in_cap=n<=cap,
                 replacement_in_plan=n*repl<=p["new_per_month"], hours_in_limit=hrs<=80,
                 after_costs_at_threshold=d*n-burden, one_fewer=d*(n-1)-burden,
                 half_price=n*(d-per/2)-burden, gross_at_threshold=n*p["price"],
                 minimum_price_at_cap=((TARGET+burden)/cap+per-d)/(1-p["fee_rate"]))
    room = lambda k: 60*(d*k-burden-TARGET)/(WAGE*k)
    change = dict(minutes_per_unit_to_target=room(n), sustainable_margin_minutes=room(lim["sustainable_ceiling"]))
    if p["label"]=="Editorial backtest checks":
        change.update(net_extra_five_minutes_per_desk=d*n-burden-WAGE*n*F(5,60),
                      assumed_client_surplus=WAGE*20*F(30,60)-p["price"],
                      client_surplus_three_extra_minutes_per_report=WAGE*20*F(27,60)-p["price"])
    return scale, change


def format_case(p, data):
    years = data["months"][:12]
    series = [r["net"] for r in years]
    rows=[dict(month=row["month"], active=row["active"], new=row["new"], expected_earned=row["accrued"],
               gross_received=row["received"], fees=row["received"]-row["proceeds"],
               other_cash_cost=row["costs"], hours=row["hours"], cash_after_costs=row["cash"],
               economic_net=row["net"], cumulative_cash=row["running_cash"], cumulative_net=row["running_net"])
          for row in data["months"]]
    return dict(launch_cost=p["setup_cash"], launch_hours=p["setup_hours"],
                year1_gross_received=sum(r["received"] for r in years), year1_cash=data["y1_cash"],
                year1_hours=p["setup_hours"]+sum(r["hours"] for r in years), year1_net=data["y1"],
                year1_avg=data["y1"]/12, year1_target=data["y1"]>=12*TARGET,
                year1_hit_months=sum(v>=TARGET for v in series), year1_loss_months=sum(v<0 for v in series),
                year1_worst=min(series), last4_avg=data["later_avg"], net16=data["total"], cash16=data["total_cash"],
                target16=data["total"]>=16*TARGET, first_hit=data["first_target"], hit_months=data["count_target"],
                loss_months=data["count_loss"], worst=data["min_month"], peak_hours=data["max_hours"],
                months_over_80h=sum(r["hours"]>80 for r in rows), uncollected_after_fees=data["unpaid"],
                max_end_cash_gap=data["funding_cash"], max_end_paid_gap=data["funding_labor"],
                prefund_cash=data["prefund_cash"], prefund_including_time=data["prefund_labor"],
                cash_fits_8=data["prefund_cash"]<=8, fully_costed_fits_8=data["prefund_labor"]<=8, months=rows)


def precision():
    # Fixed, known synthetic sample proportions; no repeated testing.
    floor = (((TARGET+160)/6+184)/.96/.30+100)/120000
    critical = 1.96
    obs = .03
    variance = (.13*.87+.10*.90)/2000
    lower = lambda c: obs - critical*math.sqrt(variance/c)
    count = math.floor(critical**2 * variance/(obs-floor)**2)+1
    assert lower(count-1) <= floor < lower(count)
    t = 0
    seen = 0
    while seen<count:
        t += 1
        seen += min(t,6)
    return dict(mature_lift_percent=100*floor, single_lower_percent=100*lower(1),
                consecutive_partner_months=count, lower_before_percent=100*lower(count-1),
                lower_after_percent=100*lower(count), trials=count*4000, first_client_readout_month=count+2,
                pooled_readout_month=t+2, pooled_partner_months=seen)


def run():
    src=BASE/"Cashflows.json"
    lead=read(src)
    checked=0
    issues=[]
    def compare(actual,want,key):
        nonlocal checked
        if isinstance(want,dict):
            if set(actual)!=set(want):
                issues.append([key,sorted(set(actual)^set(want))])
            for item in set(want)&set(actual):
                compare(actual[item],want[item],key+"/"+str(item))
            return
        if isinstance(want,list):
            if len(actual)!=len(want):
                issues.append([key,len(actual),len(want)])
            for i,(row,expected) in enumerate(zip(actual,want)):
                compare(row,expected,key+"/"+str(i))
            return
        checked+=1
        if isinstance(want,(bool,str)) or want is None:
            agree = actual==want
        else:
            tolerance = F(1,200)
            if key.endswith(("/active","/new","/replacement","/unit_contribution","/minimum_price_at_cap")):
                tolerance=F(1,20000)
            agree = actual is not None and abs(actual-want)<=tolerance
        if not agree:
            issues.append([key,actual,want])
    assert set(lead["cases"])==set(NAMES)
    for k,v in dict(duration_months=16,monthly_goal=TARGET,wage=WAGE,setup_month=0).items():
        compare(lead[k],v,k)
    for key,value in lead["sha256"].items():
        compare(digest(BASE/key),value,"hash/"+key)
    extra={}
    for name in NAMES:
        data=study(name)
        p=read(BASE/name/"Model.json")
        s,extra[name]=scale(p,data["limits"])
        expected=dict(scale=s,base=format_case(p,data["base"]),stress=format_case(p,data["stress"]),
                      zero=format_case(p,data["none"]))
        compare(lead["cases"][name],expected,name)
    out=dict(fields_checked=checked,issues=issues,lead_path_sha256=digest(src),
             editorial_and_support_sensitivity=extra, earnin_precision=precision())
    print(norm(out))
    (HERE/"Reconciliation.json").write_text(json.dumps(norm(out),indent=2)+"\n",encoding="utf-8")
    assert not issues


if __name__=="__main__":
    run()
