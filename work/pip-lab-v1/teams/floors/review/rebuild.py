"""Independent event ledger from the study protocol. No study engine imports."""
from fractions import Fraction as Q
from itertools import product
from check import M, MIN, bid, debit, fee, receipt, up, ticket, principal

PATHS = {"flat":[0]*8,"up":[10]*8,"early":[-35]+[25]*7,"late":[25]*7+[-35]}
FEES = ((20,0),(50,50_000))


def reserve(peak, ratio):
    # The original Growth interpolation at and above $100.
    core = peak - 50*M - ((peak-100*M)//18)
    return up(Q(core*ratio, 100))


def test_boundary(fees):
    m = ticket(Q(17,20), *fees)
    full = principal(16*M,*fees)
    low = principal(2*m,*fees)
    out = {"entry":m, "gap":ticket(Q(1,2),*fees), "full_buy":full, "min_buy":low}
    for cost,required in [(low,2*m),(full,16*M)]:
        for decrement in (0,1):
            n = bid(cost-decrement,*fees)
            gain = receipt(n,Q(11,10),*fees)[1] - debit(n,*fees)
            assert (gain >= required) == (decrement == 0)
    return out


def independent(high,ratio,move,path,fees,repeat,strict,omit=None):
    # Cumulative receipts less cumulative draws reconstruct each cleared balance.
    maximum = high*M
    original = maximum - (50 if high==100 else 100)*M
    op = original - reserve(maximum,ratio)
    paid = 0
    income = 0
    best_income = 0
    pending = 0
    events = []
    for step,r in enumerate([move]+PATHS[path]):
        before = original+income-paid
        lock0 = reserve(maximum,ratio)
        room = before-lock0
        if strict:
            room = min(room,820_000)
        q = bid(min(op,room),*fees) if step != omit else 0
        spend = debit(q,*fees) if q else 0
        gross,sale = receipt(q,Q(100+r,100),*fees) if q else (0,0)
        failed = not step or pending>0
        outstanding = sale is None
        if not outstanding:
            income += sale-spend
            best_income = max(best_income,income)
        cash = original+income-paid-(spend if outstanding else 0)
        mark = cash+(gross-fee(gross,*fees) if outstanding else 0)
        if not outstanding:
            maximum = max(maximum,cash)
        lock = reserve(maximum,ratio)
        assert mark >= cash >= lock >= lock0
        halted = 10*mark <= 7*maximum
        if failed:
            failure_income = income
            failure_watermark = best_income
            failure_lock = lock
            failure_step = step
        fresh = min(income-failure_income, income-failure_watermark)
        credit = max(0, min(cash-lock-op, fresh-(lock-failure_lock)))
        if outstanding:
            credit = 0
        amount = min(8*M,credit//2)
        if strict or halted or not bid(amount,*fees):
            amount = 0
        next_seed = amount if repeat and step < 8 else 0
        events.append(dict(step=step,initial=before,start_cash_lock=lock0,quantity=q,spend=spend,gross=gross,
                           sale=sale,net=None if outstanding else sale-spend,
                           budget=min(op,room),failure_step=failure_step,failure_income=failure_income,
                           watermark=best_income,failure_watermark=failure_watermark,
                           fees=(spend-q)+(gross-sale if sale is not None else 0),
                           lost_seed=pending,claimed=paid,unresolved=outstanding,
                           failed=failed,income=income,total_high=maximum,cash=cash,
                           mark=mark,locked=lock,halted=halted,credit=credit,
                           capacity=amount,next_seed=next_seed))
        if outstanding or halted:
            break
        pending = next_seed
        paid += pending
    return events


def cases():
    for key in product((100,1_000),(100,90,80),(20,0,-30,-50),PATHS,FEES,(False,True),(False,True)):
        yield key, independent(*key)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("run without -O")
    for fees in FEES:
        print(fees, test_boundary(fees))
    rows = dict(cases())
    assert len(rows)==768
    print("Independently constructed", len(rows), "cases and",sum(map(len,rows.values())),"events")

