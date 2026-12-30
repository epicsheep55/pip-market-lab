"""Fictional capped sales payments. No network, real receipts or valuation of perks."""
from fractions import Fraction as F
import re

_NUMBER = re.compile(r"(?:0|[1-9][0-9]{0,29})(?:\.[0-9]{1,18})?")
_TERMS = {"base", "capital", "entry_pct", "pool_pct", "share_pct", "cap",
          "collection_pct", "periods"}
_ROW = {"period", "gross", "refunds", "exclusions", "due", "paid_at", "default_at"}
_ZERO = F(0)


def _require(test, message):
    if not test:
        raise ValueError(message)


def _number(raw):
    _require(type(raw) is str and _NUMBER.fullmatch(raw), "nonnegative decimal string")
    return F(raw)


def _period(x):
    _require(type(x) is int and x > 0, "positive period number")
    return x


def _pct(raw, fee=False):
    value = _number(raw) / 100
    _require(value < 1 if fee else value <= 1, "percentage outside model range")
    return value


def scenario(terms, rows, as_of):
    """Model exact USD from one hypothetical contract at the end of period as_of.

    An assumed payment earns the full contractual individual amount subject to
    the remaining gross cap. No partial or estimated receipts, monetary value
    for perks, promised principal repayment or automatic renewal are modeled.
    Unknown reporting periods and unsupported assumptions raise ValueError.
    """
    _require(type(terms) is dict and set(terms) == _TERMS, "term fields")
    _require(type(terms["base"]) is str and terms["base"] in ("gross", "net"), "base")
    capital, cap = _number(terms["capital"]), _number(terms["cap"])
    _require(capital > 0 and cap > 0, "positive face and cap")
    pool, share = _pct(terms["pool_pct"]), _pct(terms["share_pct"])
    entry_fee = capital * _pct(terms["entry_pct"], fee=True)
    collection = _pct(terms["collection_pct"], fee=True)
    outlay, remaining = capital + entry_fee, cap
    horizon = min(_period(terms["periods"]), _period(as_of))
    _require(type(rows) is list and len(rows) == horizon, "complete observed periods required")
    lines = {}
    for r in rows:
        _require(type(r) is dict and set(r) == _ROW, "row fields")
        period, due = _period(r["period"]), _period(r["due"])
        _require(period <= horizon and period not in lines and due >= period, "period or due")
        paid, failed = r["paid_at"], r["default_at"]
        _require(paid is None or failed is None, "contradictory outcome")
        for event in (paid, failed):
            if event is not None:
                _require(due <= _period(event) <= as_of, "event outside observable window")
        gross, refunds, exclusions = (_number(r[k]) for k in ("gross", "refunds", "exclusions"))
        net = gross - refunds - exclusions
        _require(net >= 0, "adjustments exceed sales, no carryover modeled")
        base = gross if terms["base"] == "gross" else net
        claim = base * pool * share
        state = ("zero" if not claim else "assumed_paid" if paid is not None else
                 "defaulted" if failed is not None else
                 "scheduled" if due > as_of else "overdue")
        lines[period] = dict(period=period, due=due, paid_at=paid, default_at=failed,
                             gross_sales=gross, net_sales=net, base=base, pool=base * pool,
                             entitlement=claim, schedule_status=state, status=state, clipped=False,
                             gross_paid=_ZERO, collection_fee=_ZERO, cash_received=_ZERO)

    # Allocate each receipt in cash order. Ties go to the earlier earning period.
    receipts = [line for line in lines.values() if line["paid_at"] is not None]
    recovered_at = None
    for line in sorted(receipts, key=lambda v: (v["paid_at"], v["period"])):
        if line["entitlement"] == 0:
            continue
        gross_paid = min(line["entitlement"], remaining)
        fee = gross_paid * collection
        remaining -= gross_paid
        line.update(status="paid" if gross_paid else "capped", clipped=gross_paid < line["entitlement"],
                    gross_paid=gross_paid, collection_fee=fee, cash_received=gross_paid - fee)
        if recovered_at is None and (cap - remaining) * (1 - collection) >= outlay:
            recovered_at = line["paid_at"]
    # Nothing further fits. Keep each pre-cap timing label separately for audit.
    if remaining == 0:
        for line in lines.values():
            if line["status"] in ("overdue", "scheduled"):
                line.update(status="capped", clipped=True)
    gross_paid = cap - remaining
    cash = gross_paid * (1 - collection)
    target = outlay / (1 - collection)
    possible = bool(pool and share and cap >= target)
    return dict(hypothetical=True, actual_profit=None, as_of=as_of, basis=terms["base"],
                pool_fraction=pool, individual_fraction_of_base=pool * share,
                capital=capital, entry_fee=entry_fee, initial_outlay=outlay,
                gross_paid=gross_paid, cap_remaining=remaining, collection_fee=gross_paid * collection,
                cash_received=cash, recovered_face=min(capital, cash), face_gap=max(_ZERO, capital - cash),
                outlay_gap=max(_ZERO, outlay - cash), surplus=max(_ZERO, cash - outlay),
                net_cash=cash - outlay, outlay_recovered_at=recovered_at,
                gross_payment_needed_for_outlay=target,
                paid_base_needed_for_outlay=target / (pool * share) if possible else None,
                cap_net_of_collection=cap * (1 - collection),
                details=[lines[k] for k in sorted(lines)])
