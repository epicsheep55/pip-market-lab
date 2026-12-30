"""Reconcile the four extra nine-worker reports with their stored accounting data."""
from collections import Counter
from decimal import Decimal as D
from itertools import product


def need(ok, label):
    if not ok:
        raise ValueError(label)


def cases(obj, keys, dimensions):
    rows=obj["cases"]
    lookup={tuple(row[k] for k in keys):row for row in rows}
    need(len(rows)==len(lookup) and set(lookup)==set(product(*dimensions)),"study coverage")
    return lookup


def audit(reports):
    original={(r['budget_usd'],r['span'],r['cost'],r['strategy']):r for r in reports["crypto"]["cases"]}
    c=reports["capacity"]
    capped=cases(c,("budget_usd","span","cost"),[["8.00","40000.00"],["Long","Late"],["Base","Stress"]])
    for (budget,span,cost),r in capped.items():
        need(r["status"]==("unfunded" if budget=="8.00" else "settled")
             and r["strategy"]=="Capped" and r["open_positions"]==r["unattempted_slots"]==0,
             "capacity status")
        need(r["completed_months"]==r["months"] and r["attempted_slots"]==r["months"]*3
             ==r["refused"]+r["completed_sales"] and r["simulated_fills"]==2*r["completed_sales"],
             "capacity fills")
        need(D(budget)+D(r["net_usd"])==D(r["end_usd"]),"capacity cash")
        if budget=="8.00":
            need(r["simulated_fills"]==0 and r["end_usd"]==budget,"unfunded")
        need(set(r["controls"])=={"Quiet","Hold","Fixed","Cash"},"capacity comparators")
        for k,closing in r["controls"].items():
            control=original[budget,span,cost,k]
            need(control["end_usd"]==closing and control["status"]==r["control_status"][k],
                 "replacement changed baseline")
    need(sum(r["simulated_fills"] for r in capped.values())==c["simulated_fills"],"volume totals")

    small=cases(reports["small"],("start","cost","policy"),
        [["2020-01","2024-01"],["Base","Spread","Ticket"],["Pair","SPY","IWM","Cap","Legacy","Cash"]])
    for (start,_,policy),r in small.items():
        status="idle" if policy=="Cash" else "no_purchase" if policy in ("Cap","Legacy") else "hypothetical_sales"
        need(r["budget_usd"]==8 and r["status"]==status and r["unresolved"]==0
             and r["months"]==(78 if start=="2020-01" else 30),"fractional case")
        need(r["simulated_sales"]==r["simulated_buys"] and
             (r["simulated_buys"]>0)==(status=="hypothetical_sales"),"fractional fills")
        need(D(r["fees_usd"])==D(r["entry_fees_usd"])+D(r["exit_fees_usd"])
             and D(r["withdrawals_usd"])==0,"fractional fees")
        need(D(r["terminal_usd"])==8+D(r["net_usd"])==
             8-D(r["notional_usd"])+D(r["gross_sale_usd"])-D(r["fees_usd"])==
             D(r["idle_before_sale_usd"])+D(r["sale_net_usd"]),"fractional endpoint")

    b=reports["bills"]
    bills=cases(b,("budget_cents","fee_each_cents","lag_days"),[[800,4000000],[100,500],[7,28]])
    need(b["observed_purchases"]==b["observed_payments"]==0 and b["actual_eligibility"] is None,
         "bill status")
    for (balance,fee,_),r in bills.items():
        need(len(r["rows"])==9 and r["gaps"]==0 and r["modeled_terms"]+r["blocked_minimum"]==9,"bill count")
        orig=balance
        for y in r["rows"]:
            need(y["opening_cents"]==balance==y["debit_cents"]+y["idle_cents"],"term opening")
            if y["funded"] is True:
                need(y["received_cents"]==y["face_cents"]-fee and
                     y["received_cents"]-y["debit_cents"]==y["net_cents"]==y["gross_discount_cents"]-2*fee,
                     "bill proceeds")
                balance+=y["net_cents"]
            else:
                need(y["funded"] is False and y["debit_cents"]==0 and y["net_cents"] is None,"bill refusal")
            need(balance==y["ending_cents"],"term settlement")
        need(balance==r["ending_cents"]==orig+r["net_cents"] and
             r["charges_cents"]==2*fee*r["modeled_terms"] and r["net_cents"]==r["gross_discount_cents"]-r["charges_cents"],
             "bill endpoint")

    d=reports["depth"]
    depth=cases(d,("capital_usd","allocation_pct","fee_bps_each_side","mode"),
                [["8.00","40000.00"],[10,100],[60,120],["top","depth"]])
    equal=0
    for (balance,pct,fee,mode),r in depth.items():
        legs=r["positions"]
        need(len({x["market"] for x in legs})==len(legs)==3 and
             r["unpriced_positions"]==r["partial_exits"]==0,"depth positions")
        need(r["paper_sales"]==r["full_exits"]==r["paper_entries"]==3-r["no_entries"],"depth counts")
        need(all(D(x["quantity"])==D(x["sold"]) and D(x["residual"])==0 and
                 x["levels_used"]==(0 if x["status"]=="no_entry" else 1) for x in legs),"depth units")
        debit=sum(D(x["entry_cost"] or 0) for x in legs)
        credit=sum(D(x["proceeds"] or 0) for x in legs)
        need(debit==D(r["entry_debit_usd"]) and credit==D(r["exit_credit_usd"]) and
             D(r["ending_value_usd"])==D(r["remaining_cash_usd"])==D(balance)-debit+credit==
             D(balance)+D(r["portfolio_pnl_usd"]),"depth cash")
        if mode=="top":
            equal+=int(r["ending_value_usd"]==depth[balance,pct,fee,"depth"]["ending_value_usd"])
    need(equal==8,"extra depth changed output")
    return dict(capacity=dict(rows=len(capped),closed_lots=sum(r["completed_sales"] for r in capped.values()),
                     unfunded=4,original_unpriced_preserved=sum(r["controls"]["Quiet"] is None for r in capped.values())),
                small=dict(rows=len(small),states=dict(Counter(r["status"] for r in small.values()))),
                bills=dict(rows=len(bills),terms=sum(r["modeled_terms"] for r in bills.values()),
                       unsupported_terms=sum(r["blocked_minimum"] for r in bills.values()),
                       target_months=sum(r["months_at_target"] for r in bills.values())),
                depth=dict(rows=len(depth),same_endpoint_pairs=equal,
                      remaining_unpriced=sum(r["unpriced_positions"] for r in depth.values()),
                      actual_fills_verified=False))
