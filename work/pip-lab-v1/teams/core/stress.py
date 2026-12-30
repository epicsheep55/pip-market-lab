"""Deterministic artificial accounting challenges. These are not historical prices."""
import argparse
from experiment import encode, emit
from ledger import Credit, Settings, DOLLAR as U, PRICE as P, WEEK, offer, require
from replay import Book


def drop(next_price):
    # Clock uses integer hours. Trigger close at t=2, sale attempt at t=3.
    name = "ARTIFICIAL"
    opens = {name: [100*P, 100*P, 74*P, next_price*P, 65*P]}
    closes = {name: [100*P, 74*P, 74*P, next_price*P, 65*P]}
    b = Book("early_cash", 8*U, Settings())
    b.enter(1, opens, (name, False), [])
    b.mark(2, closes, 1, True)
    require(not b.active and not b.frozen and b.lots["g"].due == 3, "delay ignored")
    trigger_value = b.last
    b.exit_due(2, opens)
    require("g" in b.lots, "sold at trigger price")
    b.mark(3, closes, 2, True)
    b.exit_due(3, opens)
    require(b.frozen and b.max_miss > 0, "gap not recognized")
    after = b.result()
    if next_price == 50:
        require(after["open_lots"] == 1 and after["cash"] < 100 and
                after["blocked_sales"] == 1 and after["growth_sales"] == 0, "imaginary sale")
        b.exit_due(4, opens)
        require(not b.lots and b.frozen and b.records["g_sales"] == 1,
                "no recorded recovery attempt")
    return dict(trigger_net_mark=trigger_value, next_open_price=next_price,
                balance_on_attempt=after, final_after_65_open=b.result())


def restart():
    lgr = Credit()
    lgr.close(8*U, 0, 2)
    lgr.fail(10)
    lgr.close(-4*U, 11, 12)
    lgr.close(5*U, 13, 14)
    when = 5*WEEK
    good = [(j*WEEK, p) for j, p in enumerate((U, U, -U, U), 1)]
    seed, reason = lgr.quote(when, good, 100*U, 8*U)
    require(lgr.available(100*U) == U and seed == U//2 and
            offer("PAPER", when+1, 100*P, seed, Settings()) is None,
            "stale profits incorrectly counted")
    stale = dict(prior_profit=8*U, new_net=U, maximum_seed=seed,
                 order_eligible=False, performance_gate=reason)
    lgr.close(15*U, 15, 16)
    eligible = lgr.available(100*U)
    outcomes = {}
    for label, t, history in [
        ("too_soon", 3*WEEK, good[:2]), ("partial", when, good[:3]),
        ("missing_sale", when, good[:3] + [(4*WEEK, None)]),
        ("losses", when, good[:3] + [(4*WEEK, -3*U)]),
        ("three_wins_negative_sum", when, good[:2] + [(3*WEEK, -4*U), (4*WEEK, U)]),
        ("cleared", when, good)
    ]:
        value, gate = lgr.quote(t, history, 100*U, 8*U)
        outcomes[label] = dict(amount=value, reason=gate)
        require(value == (8*U if label == "cleared" else 0), "qualification failed")
    lgr.commit(8*U, when, good, 100*U, 8*U)
    try:
        lgr.commit(8*U, when, good, 100*U, 8*U)
    except ValueError:
        duplicate = "rejected"
    else:
        raise AssertionError("duplicate funding")
    lgr.fail(when + 2)
    require(lgr.available(100*U) == 0 and lgr.spent == 8*U, "reused baseline")
    other = Credit()
    other.fail(100)
    other.close(20*U, 99, 101)
    old_gain = other.available(100*U)
    other.close(-5*U, 102, 103)
    other.close(7*U, 104, 105)
    require(old_gain == 0 and other.available(100*U) == 2*U, "old position credited")
    return dict(stale=stale, profit_after_another_win=eligible, gates=outcomes,
                duplicate=duplicate, second_failure_credit=lgr.available(100*U),
                pre_failure_open_gain_eligible=old_gain, new_net_after_loss=other.available(100*U))


def custody():
    # No market behavior. A complete provider outage makes all common-custody money
    # inaccessible even if the internal accounting remains intact.
    b = Book("early_cash", 32*U, Settings())
    outage = True
    accessible = 0 if outage else b.cash
    require(b.sealed == 16*U and b.cash == 32*U and accessible == 0, "custody assumption")
    return dict(hypothetical_total=b.cash, internal_reserve=b.sealed,
                separate_receipt_verified=False, available_during_full_provider_outage=accessible,
                eventual_recovery=None, independently_protected_amount_verified=0)


def report():
    out = dict(kind="synthetic only, no historical inference", monetary_units="micro-USDT",
               gap=drop(65), rejected_sale=drop(50), ledger=restart(), custody=custody())
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    data = report()
    emit("stress.json", encode(data, True), parser.parse_args().check)
    print("Verified delayed gap exit, refused sale, later retry, restart gates and custody outage")

