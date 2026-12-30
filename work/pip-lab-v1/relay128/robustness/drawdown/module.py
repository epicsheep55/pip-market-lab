"""Reconcile fixed settlement flows and compare whole-period with winners-only deletion."""
from datetime import datetime, timedelta
from decimal import Decimal as D


def _amount(x):
    value = D(str(x))
    if not value.is_finite():
        raise ValueError("nonfinite money amount")
    return value


def _check(key, case, best):
    left, right = best["start"], best["end"]
    if datetime.fromisoformat(right) - datetime.fromisoformat(left) != timedelta(hours=168):
        raise ValueError("expected a 168-hour interval")
    cash = D(8)
    kept_debits = kept_credits = removed_debits = removed_credits = D(0)
    positive = negative = D(0)
    wins = losses = flat = kept_n = 0
    previous = ""
    for row in case["sales"]:
        t = row["exit"]
        if not t or t <= previous:
            raise ValueError(("missing or unordered settlement", key))
        previous = t
        debit, credit = _amount(row["debit"]), _amount(row["credit"])
        if not 0 < debit <= cash or credit < 0:
            raise ValueError(("invalid debit or credit", key, t))
        net = credit - debit
        cash -= debit
        cash += credit
        if cash != _amount(row["settled"]) or net != _amount(row["net"]):
            raise ValueError(("settlement mismatch", key, t))
        if left <= t < right:
            removed_debits += debit
            removed_credits += credit
            wins += int(net > 0)
            losses += int(net < 0)
            flat += int(net == 0)
            positive += max(net, 0)
            negative += min(net, 0)
        else:
            kept_debits += debit
            kept_credits += credit
            kept_n += 1

    removed = removed_credits - removed_debits
    kept = kept_credits - kept_debits
    removed_n = wins + losses + flat
    if removed_n != int(best["count"]) or removed != _amount(best["net"]) or removed != positive + negative:
        raise ValueError(("removed-period mismatch", key))
    if cash != _amount(case["cash"]) or cash != 8 + kept + removed:
        raise ValueError(("total cash mismatch", key))
    account = case.get("account", {})
    if (_amount(account.get("cash", cash)) != cash
            or int(account.get("sales", len(case["sales"]))) != removed_n + kept_n
            or any(_amount(account.get(k, 0)) for k in ("missing", "unresolved", "outstanding_debit"))):
        raise ValueError(("incomplete or inconsistent account", key))
    residual = kept + negative
    if 8 + residual != cash - positive or residual > kept:
        raise ValueError(("winner deletion failed to reconcile", key))
    amounts = dict(removed_debits=removed_debits, removed_credits=removed_credits,
                   kept_debits=kept_debits, kept_credits=kept_credits, positive_net=positive,
                   negative_net=negative, removed_net=removed, kept_net=kept, kept_cash=8 + kept,
                   winners_only_net=residual, winners_only_cash=8 + residual)
    return dict(removed_n=removed_n, kept_n=kept_n, wins=wins, losses=losses, flat=flat,
                pass_whole=kept > 0, pass_winners_only=residual > 0,
                pass_changed=kept > 0 >= residual, **{k: format(v, "f") for k, v in amounts.items()})


def analyze(cases, best):
    if cases.keys() != best.keys():
        raise ValueError("cases and intervals do not match")
    return {"|".join(key): _check(key, case, best[key]) for key, case in sorted(cases.items())}
