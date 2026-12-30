"""Local synthetic controls and conditional economics. Python 3.12, no data imports."""
from dataclasses import dataclass, replace
from pathlib import Path
import hashlib
import json
import math
import re

ROOT = Path(__file__).resolve().parent
M = json.loads((ROOT / "Model.json").read_text(encoding="utf-8"))
WAGE, SUCCESS_FEE, TICKET, RATE, GOAL = 40, .15, 20_000, .30, 4_000
assert M["price"] == RATE * TICKET * SUCCESS_FEE
assert M["frequency"] == "once" and M["churn_rate"] == 1
assert M["fee_rate"] == .25
# Whole fictional USD amounts in this deliberately small demonstration.
@dataclass(frozen=True)
class Payment:
    entity: str
    supplier: str
    ref: str
    usd: int = 5000
    currency: str = "USD"
    payment_id: str = "A"
    settled: bool = True

@dataclass(frozen=True)
class Review:
    prior: bool = False
    confirmed: bool = False
    incremental: bool = False
    refunded: int = 0
    credit: int = 0
    fee_collected: int = 0
    refund_month: int = 2
    collection_month: int = 3

def normalize(ref):
    return re.sub("[^A-Z0-9]", "", ref.upper())

def check_pair(pair, review, as_of=3):
    a, b = pair
    if min(a.usd, b.usd) <= 0 or min(review.refunded, review.credit, review.fee_collected) < 0:
        raise ValueError("invalid amounts")
    if a.payment_id == b.payment_id and a != b:
        raise ValueError("inconsistent record for a payment")
    if review.refunded + review.credit > b.usd:
        raise ValueError("remedy above payment")
    if review.refunded and review.refund_month < 1:
        raise ValueError("refund predates payment")
    if review.fee_collected and review.collection_month < review.refund_month:
        raise ValueError("fee predates refund")
    same_scope = (a.entity, a.supplier) == (b.entity, b.supplier)
    exact = same_scope and a.ref == b.ref and bool(a.ref.strip())
    distinct_cash = a.settled and b.settled and all([a.payment_id, b.payment_id]) and a.payment_id != b.payment_id
    comparable = (a.usd, a.currency) == (b.usd, b.currency) and b.currency == "USD"
    match = bool(normalize(a.ref)) and normalize(a.ref) == normalize(b.ref)
    flag = bool(same_scope and distinct_cash and comparable and match)
    attributable = (flag and not exact and not review.prior and review.confirmed and review.incremental)
    eventual = review.refunded if attributable else 0
    if review.fee_collected * 100 > eventual * 15:
        raise ValueError("unsupported fee")
    eligible = eventual if as_of >= review.refund_month else 0
    received = review.fee_collected if as_of >= review.collection_month else 0
    return dict(exact=exact, flag=flag, attributed_bank_refund=eligible,
                fee_due_on_refund=round(eligible * SUCCESS_FEE, 2), fee_received=received)

def fixtures():
    a = Payment("Entity1", "S1", "INV-51")
    b = replace(a, ref="inv-51", payment_id="B")
    cash = Review(confirmed=True, incremental=True, refunded=5000, fee_collected=750)
    empty = Review()
    # Each row is its own two-entry batch. A and B are scoped to that row.
    cases = {
        "case_difference": (b, cash),
        "partial_refund": (replace(b, ref="INV 51"), replace(cash, refunded=500, fee_collected=75)),
        "fee_uncollected": (b, replace(cash, fee_collected=0)),
        "exact_incumbent": (replace(b, ref=a.ref), replace(cash, fee_collected=0)),
        "already_in_progress": (b, replace(cash, prior=True, fee_collected=0)),
        "unverified_increment": (b, replace(cash, incremental=False, fee_collected=0)),
        "legitimate_recurrence": (b, empty),
        "credit_only": (b, Review(confirmed=True, incremental=True, credit=5000)),
        "unpaid": (replace(b, settled=False), empty),
        "currency_differs": (replace(b, currency="EUR"), empty),
        "different_entity": (replace(b, entity="Entity2"), empty),
        "different_supplier": (replace(b, supplier="S2"), empty),
        "different_amount": (replace(b, usd=4999), empty),
        "same_payment_imported_twice": (a, empty),
        "digit_error_challenge": (replace(b, ref="INV-52"), Review(confirmed=True)),
    }
    results = {name: check_pair((a, other), review) for name, (other, review) in cases.items()}
    assert not results["digit_error_challenge"]["flag"]
    assert results["legitimate_recurrence"]["flag"]
    assert results["exact_incumbent"]["exact"] and results["same_payment_imported_twice"]["exact"]
    assert {name for name, row in results.items() if row["flag"]} == set(list(cases)[:8])
    assert {name for name, row in results.items() if row["fee_received"]} == {"case_difference", "partial_refund"}
    def amounts(month):
        lines = [check_pair((a, other), r, month) for other, r in cases.values()]
        return [sum(x[field] for x in lines) for field in ("attributed_bank_refund", "fee_due_on_refund", "fee_received")]
    assert amounts(1) == [0, 0, 0] and amounts(2) == [10500, 1575, 0] and amounts(3) == [10500, 1575, 825]
    reject = {
        "conflicting_payment": (replace(b, payment_id="A"), empty),
        "fee_above_cap": (b, replace(cash, fee_collected=751)),
        "refund_plus_credit_too_high": (b, replace(cash, credit=1)),
        "premature_fee": (b, replace(cash, collection_month=1)),
        "fee_on_known_finding": (b, replace(cash, prior=True)),
        "fee_on_unverified_case": (b, replace(cash, incremental=False)),
        "negative_receipt": (b, replace(cash, fee_collected=-1))
    }
    for name, (other, review) in reject.items():
        try:
            check_pair((a, other), review)
        except ValueError:
            continue
        raise AssertionError(name)
    return {"synthetic_pairs": results, "invalid_rejected": list(reject),
            "fields": ["incremental_refund", "gross_fee_due", "gross_fee_received"],
            "synthetic_totals_by_month": {m: amounts(m) for m in (1, 2, 3)}}

def run(n=M["new_per_month"], probability=RATE, lag=M["lag_months"], ticket=TICKET, drop_one=False):
    hours = M["fixed_hours"] + n * (M["fulfillment_hours"] + M["cac_hours"])
    outlay = M["fixed_cash"] + n * (M["variable_cash"] + M["cac_cash"])
    rows, cash, peak = [], 0, 0
    for month in range(1, 17):
        wins = 0 if month <= lag else n * probability - int(drop_one and month == lag + 1)
        assert wins >= 0
        gross = round(wins * ticket * SUCCESS_FEE, 2)
        cost = outlay + (month == 1) * M["setup_cash"]
        used_hours = hours + (month == 1) * M["setup_hours"]
        before_labor = gross * (1 - M["fee_rate"]) - cost
        cash += before_labor
        if month <= 12:
            peak = max(peak, -cash)
        rows.append(dict(month=month, gross_fee=gross, cash_net_before_labor=before_labor,
                         hours=used_hours, economic_net=before_labor - used_hours * WAGE))
    def summary(period):
        return {k: sum(row[k] for row in period) for k in rows[0] if k != "month"}
    return dict(batches_month=n, success_rate=probability, ticket=ticket, collection_lag=lag,
                first_12=summary(rows[:12]), later_4=summary(rows[12:]), mature=rows[-1]["economic_net"],
                year_one_peak_month_end_cash_deficit=peak, months=rows)

def binomial(n):
    cost = -run(n, probability=0)["mature"]
    contribution = TICKET * SUCCESS_FEE * (1-M["fee_rate"])
    def below(target):
        return round(sum(math.comb(n, k) * RATE**k * (1-RATE)**(n-k)
                         for k in range(n+1) if contribution*k - cost < target), 8)
    return dict(wins_needed=math.ceil((GOAL+cost)/contribution), probability_below_goal=below(GOAL),
                probability_loss=below(0), net_if_two_succeed=contribution*2-cost)

scenarios = dict(base=run(), half_volume=run(3), half_success=run(probability=.15),
                 joint=run(3, .15), slow=run(lag=4), no_buyer=run(0), no_success=run(probability=0),
                 minus_one=run(drop_one=True), capacity=run(10), smaller_refund=run(ticket=3000))
first = next(i for i in range(1,100) if run(i)["first_12"]["economic_net"] >= GOAL * 12)
mature = next(i for i in range(1,100) if run(i)["mature"] >= GOAL)
assert (first, mature) == (13, 10)
assert scenarios["base"]["first_12"]["economic_net"] == 21680
assert scenarios["capacity"]["first_12"]["economic_net"] == 38120
assert scenarios["joint"]["mature"] == 137.5
receipt = {"status":"synthetic_only_no_client_data", "usd_per_hour":WAGE, "fixed_case_aftermath":fixtures(),
           "minimum_new_per_month":{"first_year":first, "mature":mature},
           "mature_binomial":{n:binomial(n) for n in (6,10)}, "scenarios":scenarios,
           "sha256":{name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest()
                     for name in ("Plan.md","Model.json","Challenge.md","test_recovery.py")}}
(ROOT / "Results.json").write_text(json.dumps(receipt,indent=2)+"\n",encoding="utf-8")
for name,row in scenarios.items():
    print(name, row["first_12"], row["mature"], row["year_one_peak_month_end_cash_deficit"])
print(receipt["mature_binomial"])
