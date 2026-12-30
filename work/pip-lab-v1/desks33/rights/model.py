"""Fictional finite rights in integer US cents. Pure functions; no lookup or placement."""
from collections import Counter

PRICE=100_000
ENTRY=1_000
COST=PRICE+ENTRY
TARGET=400_000
START={"tiny":800,"single":4_000_000,"scaled":4_000_000}


def need(test):
    if not test:
        raise ValueError("cash_identity")


def uint(x):
    return type(x) is int and x>=0


def charge(amount,bp):
    need(uint(amount) and uint(bp) and bp<=10_000)
    return (amount*bp+9999)//10000


def paid(q,gross,amount,**ledger):
    fee=charge(amount,200)
    return dict(quarter=q,gross=gross,allocated=amount,receipt_month=3*q+1 if amount else None,
                collected=amount,fee=fee,net=amount-fee,written_off=0,**ledger)


def license_stream(loss):
    need(type(loss) is bool)
    advance=45_000
    out=[]
    for q,scheduled in enumerate((60_000,50_000,40_000,30_000),1):
        received=scheduled//2 if loss and q>2 else scheduled
        applied=min(advance,received)
        advance-=applied
        left=received-applied
        admin=charge(left,1_000)
        distributable=left-admin
        investor=distributable*8_000//10_000
        outside=distributable-investor
        need(applied+admin+investor+outside==received)
        out.append(paid(q,received,investor,recoupment=applied,unrecouped=advance,
                        administration=admin,other_holders=outside))
    return out


def ownership(distribute):
    need(type(distribute) is bool)
    out=[]
    for q,gross in enumerate((2_400_000,2_000_000,1_600_000,1_200_000),1):
        refunds=gross//10
        after=gross-refunds
        reserve=min(after,1_000_000)
        lender=min(500_000,after-reserve)
        available=after-reserve-lender
        declared=available//2 if distribute else 0
        amount=declared*250//10_000
        other=declared-amount
        retained=available-declared
        need(refunds+reserve+lender+retained+other+amount==gross)
        out.append(paid(q,gross,amount,refunds=refunds,reserve=reserve,lender=lender,
                        available=available,distributed=declared,other_holders=other,
                        retained=retained))
    return out


def cases(revenue):
    need(type(revenue) is dict and set(revenue)=={"first","junior","lower_sales","lag","default_25","default_zero"})
    return {**revenue,"royalty":license_stream(False),"royalty_loss":license_stream(True),
            "equity_none":ownership(False),"equity_half":ownership(True)}


def require_schedule(rows):
    need(type(rows) is list and len(rows)==4)
    for q,r in enumerate(rows,1):
        need(type(r) is dict and type(r["quarter"]) is int and r["quarter"]==q)
        need(all(uint(r[k]) for k in ("gross","allocated","collected","fee","net","written_off")))
        need(r["gross"]>=r["allocated"]==r["collected"]+r["written_off"])
        need(r["fee"]==charge(r["collected"],200) and r["net"]==r["collected"]-r["fee"])
        need((r["receipt_month"] is None and not r["collected"]) or
             (uint(r["receipt_month"]) and 3*q<r["receipt_month"]<=16 and r["collected"]>0))


def monthly(rows,start,lots):
    """Monthly ledger before tax. Gross amounts are individual collections, never issuer sales."""
    require_schedule(rows)
    need(uint(start) and uint(lots) and COST*lots<=start)
    cash=start-lots*COST
    paid_out=0
    account=[]
    for month in range(1,17):
        open_cash=cash
        proceeds=[r for r in rows if r["receipt_month"]==month]
        gross=lots*sum(r["collected"] for r in proceeds)
        fees=lots*sum(r["fee"] for r in proceeds)
        received=gross-fees
        cash+=received
        target=TARGET if month<=12 else 0
        withdrawal=target if cash-target>=start else 0
        cash-=withdrawal
        paid_out+=withdrawal
        need(cash>=0 and (withdrawal==0 or cash>=start))
        need(open_cash+gross==cash+fees+withdrawal)
        account.append(dict(month=month,opening=open_cash,gross=gross,fees=fees,received=received,
                            withdrawal=withdrawal,scheduled=target,closing=cash))
    need(paid_out<=12*TARGET)
    return account


def account(rows,mode):
    start=START[mode]
    lots=1 if mode=="single" else start//COST
    spent=COST*lots
    ledger=monthly(rows,start,lots)
    def snapshot(month):
        t=ledger[:month]
        received=sum(x["received"] for x in t)
        withdrawn=sum(x["withdrawal"] for x in t)
        cash=t[-1]["closing"]
        principal=min(received,PRICE*lots)
        entry=min(received-principal,ENTRY*lots)
        # Future net is ex-post scenario information, never available in the financing test.
        pending=sum(x["received"] for x in ledger[month:])
        surplus=received-spent
        need(start+surplus==cash+withdrawn and received==principal+entry+max(0,surplus))
        return dict(received=received,gross=sum(x["gross"] for x in t),fees=sum(x["fees"] for x in t),
                    surplus=surplus,pending=pending,cash=cash,principal_back=principal,
                    entry_back=entry,unrecovered=max(0,-surplus))
    paid=[x["month"] for x in ledger if x["withdrawal"]>0]
    a,b=snapshot(12),snapshot(16)
    need(a["pending"]+a["received"]==b["received"] and b["pending"]==0)
    return dict(start=start,lots=lots,cost=spent,missed=12-len(paid),
                withdrawals=len(paid)*TARGET,by12=a,by16=b,renewed=0,
                paid_months=paid,affordable12=a["cash"]//COST)


def controls(rows):
    """Illustrative capacity, with missing verification holding every real scenario in cash."""
    require_schedule(rows)
    gross_recovery=sum(r["allocated"] for r in rows)
    uncollected=sum(r["written_off"] for r in rows)
    recovery_month=next((m for m in range(1,17) if
                         sum(x["net"] for x in rows if x["receipt_month"] and x["receipt_month"]<=m)>=COST),None)
    return dict(allocated=gross_recovery,write_off=uncollected,break_even_month=recovery_month,
                last_receipt=max((r["receipt_month"] for r in rows if r["receipt_month"]),default=None),
                eligibility_verified=False,costs_verified=False,repeat_inventory_verified=False,
                observed_cashflows=0,verified_new_lots=0)


def build(revenue):
    offerings=cases(revenue)
    portfolios={name:{mode:account(rows,mode) for mode in START} for name,rows in offerings.items()}
    detail={name:monthly(rows,START["scaled"],START["scaled"]//COST) for name,rows in offerings.items()}
    claims={name:controls(rows) for name,rows in offerings.items()}
    return dict(scope="Fictional rights only. No placement, verified earnings or accrued interest.",
                unit="USD cents",scenarios=offerings,portfolios=portfolios,scaled_months=detail,
                per_lot=claims,assumed_all_in_cost=COST,annual_surplus_test=TARGET*12,
                held_cash_if_unverified={"tiny":800,"large":4_000_000},real_purchases=0,
                real_distributions=0,confirmed_monthly_surplus=None)
