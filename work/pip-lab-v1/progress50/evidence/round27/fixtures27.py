"""Entirely invented evidence for exercising the cash supplement."""
from common import digest, example_row, example_rule
from contract import SEPARATE


def bind(row, event):
    """Model a test signoff reproducibly. This does not identify a real reviewer."""
    clean = {k:v for k,v in event.items() if k not in ("review_ref", "source_ref")}
    return digest(dict(source=event["source_ref"], event=clean, sale=row["review_ref"]))


def payment(row, n, time, amount):
    event = dict(id=f"return-{n}", trade_id=row["id"], rule=row["rule"],
                 at=time, amount=amount, sequence=n,
                 source_ref=digest(["fixture credit", n, time, amount]))
    return dict(event, review_ref=bind(row, event))


def attach(row, deposit):
    for k in ("review_ref", "costs_ref"):
        row.pop(k, None)
    amounts = dict(entry_fee=1000, setup=2000, refundable_setup=deposit)
    if row["status"] == "closed":
        amounts["exit_fee"] = 2000
    items = {key:dict(amount=value, source=digest(["fixture item",key,value]))
             for key,value in amounts.items()}
    costs = dict(role="costs", record=digest(row), items=items)
    row["costs_ref"] = digest(costs)
    result = {row["costs_ref"]:costs}
    if row["status"] == "closed":
        checked = dict(role="evidence", record=digest(row), costs_ref=row["costs_ref"], confirmed=True)
        row["review_ref"] = digest(checked)
        result[row["review_ref"]] = checked
    else:
        row["review_ref"] = None
    return result


def example(deposit=100000, status="closed", credits=None, due_at=None,
            as_of="2026-02-28T23:59:59Z"):
    rule = example_rule()
    rule.pop("hash")
    rule["costs"] += SEPARATE
    rule["hash"] = digest(rule)
    row = dict(example_row(), rule=rule["hash"], status=status,
               after_entry=8000000-503000-deposit, after=7995000-deposit)
    if status == "open":
        row.update(exit=None, exit_ref=None, reason="Missing exact sale", after=row["after_entry"])
    receipts = attach(row, deposit)
    case = dict(rule=rule, rows=[row], receipts=receipts, history=[], reviews=[], as_of=as_of,
                market=[False]*4, candidate_rule=[False]*4, challenges=[False]*4)
    if credits is None:
        credits = [("2026-02-01T00:00:00Z", deposit)] if deposit and status == "closed" else []
    refunds = [payment(row,i,at,amount) for i,(at,amount) in enumerate(credits, 2)]
    claim = dict(trade_id=row["id"], refundable_setup=deposit, due_at=due_at)
    return dict(case=case, claims=[claim] if deposit else [], refunds=refunds)
