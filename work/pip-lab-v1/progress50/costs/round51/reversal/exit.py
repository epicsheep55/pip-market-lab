"""PIP-400. Resolve one paid lot from the supplied hourly records, without a cash update."""
from datetime import datetime, timedelta
from decimal import Decimal as D, DecimalException, Inexact, localcontext


DOWN = D(".999")
STAMP = "%Y-%m-%dT%H:00Z"


def _check(condition, reason):
    if not condition:
        raise ValueError(reason)


def _positive(value):
    return type(value) is D and value.is_finite() and value > 0


def _price(ref, units, rule, when, kind):
    # ideas/round25/critic/check.py valid and bid, shared by round37.
    tick = rule["tick"]
    price = (ref * DOWN // tick) * tick
    _check(price > 0 and price % tick == 0 and units % rule["step"] == 0
           and rule["minimum"] <= units <= rule["maximum"]
           and max(rule["quote_min"], rule["min_funds"]) <= price * units <= rule["quote_max"],
           f"Invalid {kind} at {when}")
    return price


def sell(bars, feed, symbol, entry, order, rule, micro):
    """Return a complete sale or withhold on any invalid observation through the exit."""
    try:
        with localcontext(prec=96) as ctx:
            ctx.traps[Inexact] = True
            start = datetime.strptime(entry, STAMP)
            _check(start.strftime(STAMP) == entry, "Expected a UTC hour")
            _check(type(micro) is int and micro >= 0, "Invalid per-side charge")
            fixed = D(micro) / 1_000_000
            units, buy, debit = (order[k] for k in ("units", "buy", "debit"))
            _check(all(_positive(x) for x in (units, buy, debit, rule["tick"], rule["step"])),
                   "Invalid paid lot or increment")
            _check(all(type(rule[k]) is D and rule[k].is_finite() and rule[k] >= 0
                       for k in ("minimum", "maximum", "quote_min", "quote_max", "min_funds")),
                   "Invalid size bounds")
            stop = buy * D(".85")
            for elapsed in range(25):
                when = (start + timedelta(hours=elapsed)).strftime(STAMP)
                row = bars.get((feed, symbol, when))
                _check(row is not None, f"Missing holding hour at {when}")
                opening, low, close = (row.get(k) for k in ("open", "low", "close"))
                _check(all(_positive(x) for x in (opening, low, close)) and low <= min(opening, close),
                       f"Invalid holding hour at {when}")
                if elapsed == 0:
                    raw_entry = opening
                # ideas/round37/critic/accounts.py price: the timed open comes
                # before that hour's low. No further closes are needed after exit.
                if elapsed == 24:
                    reason, raw_exit = "time", opening
                elif low <= stop:
                    reason, raw_exit = "stop", min(stop, opening)
                else:
                    _price(close, units, rule, when, "mark")
                    continue
                price = _price(raw_exit, units, rule, when, "exit")
                credit = units * price * DOWN - fixed
                net = credit - debit
                gross = units * (raw_exit - raw_entry)
                _check(credit > 0 and net <= gross, f"Invalid settlement at {when}")
                return dict(exit=when, reason=reason, sell=price, credit=credit, net=net, gross=gross)
    except (ArithmeticError, AttributeError, DecimalException, KeyError, TypeError) as exc:
        raise ValueError("Missing or invalid exit input") from exc
    raise ValueError("Unresolved sale")


def tests():
    start = datetime(2026, 1, 31, 1)
    hours = [(start + timedelta(hours=i)).strftime(STAMP) for i in range(25)]
    rule = {k: D(v) for k, v in dict(tick=".01", step=".001", minimum=".001", maximum="10",
                                     quote_min=".1", min_funds=".1", quote_max="100",
                                     quote_step=".17").items()}
    base = dict(open=D(100), low=D(95), close=D(99))
    tape = {("other", "X", date): dict(base) for date in hours}

    def trial(changes=None, fee=0, bounds=None, **order_changes):
        bars = tape.copy()
        for i, fields in (changes or {}).items():
            key = ("other", "X", hours[i])
            if fields is None:
                del bars[key]
            else:
                bars[key] = dict(base, **fields)
        order = dict(units=D(".006"), buy=D("100.10"), debit=D(".6012006") + D(fee) / 1_000_000)
        order.update(order_changes)
        return sell(bars, "other", "X", hours[0], order, dict(rule, **(bounds or {})), fee)

    timed = trial()
    touched = trial({0: dict(low=D("85.085")), 1: None}, fee=200)
    gap = trial({4: dict(open=D(80), low=D(70), close=D(75)), 5: None})
    checks = {
        "full day crossing month": timed == dict(exit="2026-02-01T01:00Z", reason="time",
            sell=D("99.90"), credit=D(".5988006"), net=D("-.0024"), gross=D(0)),
        "timed sale before low": trial({24: dict(low=D(20), close=D(21))}) == timed,
        "entry stop and no future read": touched["reason"] == "stop" and touched["exit"] == hours[0],
        "threshold from adjusted buy": touched["sell"] == D("84.99") and touched["gross"] == D("-.08949"),
        "sale commission then fixed": touched["credit"] == D(".50923006"),
        "tiny amount above threshold": trial({0: dict(low=D("85.085001"))}) == timed,
        "last eligible stop": trial({23: dict(low=D(85)), 24: None})["exit"] == hours[23],
        "gap uses worse opening": gap["sell"] == D("79.92") and gap["gross"] == D("-.12"),
        "first stop wins": trial({4: dict(low=D(84)), 5: dict(low=D(65))})["exit"] == hours[4],
        "sale open only": trial({24: dict(open=D("100.03"))})["gross"] == D(".00018"),
        "600 per side": trial(fee=600)["net"] == D("-.0036"),
        "30000 per side": trial(fee=30_000)["net"] == D("-.0624"),
        "strict high mark ignored on stop": trial({0: dict(low=D(84), close=D(20_000))})["exit"] == hours[0],
    }
    for label, valid in checks.items():
        assert valid, label
    count = len(checks)
    invalid = [
        dict(changes={0: None}), dict(changes={12: None}), dict(changes={24: None}),
        dict(changes={1: dict(low=D(101))}), dict(changes={24: dict(open=D("NaN"))}),
        dict(changes={1: dict(close=None)}), dict(changes={0: dict(low=D(0))}),
        dict(changes={6: dict(close=D(20_000))}),
        dict(changes={24: dict(open=D(12), low=D(11))}),
        dict(changes={6: dict(open=D(10), low=D(9))}),
        dict(bounds=dict(quote_min=D(".6"))), dict(bounds=dict(min_funds=D(".6"))),
        dict(bounds=dict(minimum=D(".007"))), dict(bounds=dict(maximum=D(".005"))),
        dict(bounds=dict(step=D(".005"))), dict(bounds=dict(tick=D(0))),
        dict(fee=-1), dict(fee=600_000), dict(debit=D(".1")),
    ]
    for args in invalid:
        try:
            trial(**args)
        except ValueError:
            count += 1
        else:
            raise AssertionError(("Invalid synthetic holding accepted", args))
    return count
