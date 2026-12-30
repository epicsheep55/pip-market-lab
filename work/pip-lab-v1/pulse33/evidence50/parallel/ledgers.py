"""Cross-check stored terminal records only, without replaying any strategy."""
from collections import Counter,defaultdict
import csv
from decimal import Decimal as D
from hashlib import sha256
import io
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]


def need(check,reason):
    if not check:
        raise ValueError(reason)


def month_key(x):
    y,m=map(int,x.split("-"))
    need(y>0 and 1<=m<=12 and f"{y:04d}-{m:02d}"==x,"invalid month")
    return y*12+m-1


def month_text(key):
    y,m=divmod(key,12)
    return f"{y:04d}-{m+1:02d}"


def continuous(rows,field):
    periods=[month_key(r[field]) for r in rows]
    need(periods and periods==list(range(periods[0],periods[-1]+1)),"discontinuous ledger")


def evidence(path,pin=None):
    p=ROOT/path
    need(p.resolve()==p and p.is_file(),"unexpected evidence path")
    data=p.read_bytes()
    if pin:
        need(sha256(data).hexdigest()==pin,"ledger bytes changed")
    return data


def read_csv(file,pin):
    return list(csv.DictReader(io.StringIO(evidence(file,pin).decode("utf-8-sig"),newline=""),strict=True))


def index(table,key):
    lookup={key(r):r for r in table}
    need(len(lookup)==len(table),"duplicate case")
    return lookup


def stocks(data):
    pins=json.loads(evidence("ideas/Release.json"))["files"]
    original=json.loads(evidence("ideas/critic/Check.json",pins["critic/Check.json"]))["cases"]
    table={(a,b,c):point for a,plans in data["accounts"].items()
                       for b,strategies in plans.items() for c,point in strategies.items()}
    total=0
    max_error=D(0)
    for check in original:
        suffix="" if check["period"]=="full" else "_"+check["period"]
        case=table.pop((str(check["capital"]),check["cost"]+suffix,check["rule"]))
        rows=check["monthly"]
        continuous(rows,"month")
        need(len(rows)==case["months"],"incomplete stock months")
        need(rows[-1]["month"]==("2020-12" if suffix=="_early" else "2026-06"),"stock endpoint")
        need(D(rows[-1]["closing"])==D(check["cash"]),"separate ledger cash")
        for k,v in (("cash",D(rows[-1]["closing"])),("fees",sum(D(m["fees"]) for m in rows)),
                    ("turnover",sum(D(m["turnover"]) for m in rows))):
            delta=abs(v-D(str(case[k])))
            need(delta<=D("0.00000051"),"stock rounding")
            max_error=max(max_error,delta)
        for k,ref in (("buys","buys"),("sales","sales"),("full_closures","closures")):
            need(case[k]==sum(m[ref] for m in rows),"stock fills")
        total+=len(rows)
    need(not table and len(original)==36,"incomplete stock coverage")
    return dict(alternatives=len(original),months=total,terminal_rows=len(original),
                max_absolute_usd_error=str(max_error),ledger_sha256=pins["critic/Check.json"],
                scope="Independent monthly ledger. Closures and partial sales differ.")


def crypto(data):
    pins=json.loads(evidence("robustness/Pins.json"))
    settled=read_csv("robustness/Settled.csv",pins["Settled.csv"])
    months=read_csv("robustness/Months.csv",pins["Months.csv"])
    key=lambda r:tuple(r[k] for k in ("span","cost","budget_usd","strategy"))
    ledger=defaultdict(list)
    sales=defaultdict(list)
    for entry in months:
        ledger[key(entry)].append(entry)
    for sale in settled:
        need(sale["entry"]<=sale["exit"] and D(sale["units"])>0 and
             D(sale["credit"])-D(sale["debit"])==D(sale["net"]),"crypto sale")
        sales[key(sale)].append(sale)
    open_lots=partial_sales=0
    for case_key,row in index(data["cases"],key).items():
        lines=ledger.pop(case_key,[])
        closed=sales.pop(case_key,[])
        need(len(closed)==row["completed_sales"],"sale count")
        need(2*len(closed)+row["open_positions"]==row["simulated_fills"],"lot count")
        if row["status"]=="withheld":
            need(not lines and row["end_usd"] is None and row["open_positions"]>0 and
                 row["completed_months"]<row["months"] and
                 all(t["exit"]<row["blocked_exit"] for t in closed),"false crypto terminal")
            open_lots+=row["open_positions"]
            partial_sales+=len(closed)
            continue
        continuous(lines,"month")
        need(len(lines)==row["months"] and lines[-1]["month"]=="2026-11","crypto endpoint")
        end=D(lines[-1]["cash_usd"])
        need(end==D(lines[-1]["liquidation_usd"]) and int(lines[-1]["open_positions"])==0,"open balance")
        balance=D(row["budget_usd"])+sum(D(t["net"]) for t in closed)
        need(end==balance and abs(end-D(row["end_usd"]))<=D(".005"),"settled crypto balance")
        need(abs(sum(D(t["fees"]) for t in closed)-D(row["fees_usd"]))<=D(".005"),"settled crypto cost")
    need(not ledger and not sales,"unmatched coin record")
    return dict(months=len(months),settled_sales=len(settled),partial_path_sales=partial_sales,
                open_lots=open_lots,terminal_rows=sum(r["month"]=="2026-11" for r in months),
                ledger_sha256={k:pins[k] for k in ("Months.csv","Settled.csv")},
                scope="Closed lots remain counted in withheld paths. No terminal cash inferred.")


def property_cases(data):
    receipt=json.loads(evidence("costs/Release.json"))
    evidence("costs/Result.json",receipt["Result.json"])
    target=data["assumptions"]["target_monthly_cents"]
    need(target==400000 and data["assumptions"]["minimum_buy_cents"]==2500,"bill or minimum changed")
    baskets=Counter()
    for row in data["cases"]:
        bps=row["fee_bps"]
        fee=lambda gross:100+(gross*bps+9999)//10000
        minimum=2500+fee(2500)
        need(row["minimum_debit_cents"]==minimum and row["eligible_model"] is
             (row["budget_cents"]>=minimum),"opening eligibility")
        if not row["eligible_model"]:
            need(row["entry"] is row["hold"] is row["target"] is None,"unsupported property")
            baskets["no_entry"]+=1
            continue
        hold,bill,entry=row["hold"],row["target"],row["entry"]
        gross=entry["gross_cents"]
        need(gross+fee(gross)+entry["idle_cents"]==row["budget_cents"]<gross+1+fee(gross+1)
             and fee(gross)==entry["fee_cents"],"opening fees")
        gross_hold=hold["ending_cents"]+hold["sale_fee_cents"]-entry["idle_cents"]
        need(hold["ending_cents"]==row["budget_cents"]+hold["net_cents"] and
             fee(gross_hold)==hold["sale_fee_cents"],"hold arithmetic")
        paid=bill["paid_months"]
        full=paid==row["months"]
        need(bill["paid_cents"]==paid*target and bill["simulated_sales"]==paid+int(not full),
             "paid months or sales")
        expected=None if full else month_text(month_key(row["opening"][:7])+paid+1)
        need(expected==bill["first_miss"],"first unpaid bill")
        # The final sale can cover the last bill or stop at the first unpaid one.
        prior_sales=bill["simulated_sales"]-1
        gross_bill=((target+100)*10000+9999-bps)//(10000-bps)
        last_fee=bill["sale_fees_cents"]-prior_sales*fee(gross_bill)
        last_gross=bill["ending_cents"]+last_fee-entry["idle_cents"]+int(full)*target
        need(gross_bill-fee(gross_bill)==target and fee(last_gross)==last_fee and
             (full or 0<=bill["ending_cents"]<target),"withdrawal arithmetic")
        baskets["eligible"]+=1
        if row["window"].isdigit() and row["months"]==12:
            baskets["annual"]+=1
            baskets["paid_all"]+=int(full)
            baskets["retained_capital"]+=int(full and bill["ending_cents"]>=row["budget_cents"])
    return dict(**baskets,terminal_rows=baskets["eligible"],ledger_sha256=receipt["Result.json"],
                scope="Cents and fee identities for two alternatives per eligible row. No independent price path.")


def combined(data):
    pin=json.loads(evidence("challenge/critic/Check.json"))["independent_sha256"]
    separate=json.loads(evidence("challenge/critic/Independent.json",pin))
    need(separate["columns"]==["month","liquidation","core","available_cash","paid_fees","buys","sales"],
         "wrong columns")
    key=lambda r:tuple(r[k] for k in ("budget_usd","cost","policy","start"))
    cases=index(data["cases"],key)
    months=0
    for k,row in index(separate["cases"],key).items():
        submitted=cases.pop(k)
        lines=row["ledger"]
        continuous(lines,0)
        end=lines[-1]
        need(len(lines)==submitted["months"] and lines[0][0]==submitted["start"] and
             end[0]==submitted["end"],"combined dates")
        need(end[1:]==[submitted[k] for k in ("terminal_usd","core_usd","outside_core_usd","fees_usd",
                                               "simulated_buys","simulated_sales")],"last combined row")
        need(D(end[1])==D(end[2])+D(end[3])==D(row["end_usd"]),"reserve double count")
        need(D(end[1])==D(row["budget_usd"])-D(row["buy_debits_usd"])+D(row["net_sales_usd"]),
             "combined settlement")
        if submitted["stop_month"]:
            stop=next(t for t in lines if t[0]==submitted["stop_month"])
            need(all(t[1:]==stop[1:] for t in lines if t[0]>stop[0]),"activity after stop")
        months+=len(lines)
    need(not cases,"unmatched combined case")
    return dict(months=months,terminal_rows=len(separate["cases"]),ledger_sha256=pin,
                scope="The reserve belongs inside each modeled balance. Intermediate holdings are conditional.")


def proof(name,report):
    return {"stocks":stocks,"crypto":crypto,"property":property_cases,"combined":combined}[name](report)
