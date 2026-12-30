"""Reconstruct independent exclusions from the original PIP-388 realized net."""
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal as D, Inexact, InvalidOperation, localcontext


def _need(ok, reason):
    if not ok:
        raise ValueError(reason)


def _number(row, field):
    raw = row.get(field)
    _need(type(raw) is str and raw.strip(), "Missing " + field)
    try:
        number = D(raw)
    except InvalidOperation as exc:
        raise ValueError("Invalid " + field) from exc
    _need(number.is_finite(), "Nonfinite " + field)
    return number


def _winner(groups):
    # An absent group or zero-sale month cannot win a strictly positive test.
    best = max(groups.values(), default=D(0))
    return min((k for k, v in groups.items() if v == best), default="") if best > 0 else ""


def select(account: dict, sales: list[dict], summary: dict):
    """Preserve every retained row object and its original position in the sequence."""
    with localcontext(prec=96) as ctx:
        ctx.traps[Inexact] = True
        key = tuple(account[k] for k in ("window", "feed", "micro"))
        _need(key[0] in ("full", "restart") and key[1] in ("kucoin", "binance")
              and key[2] in ("0", "200"), "Unexpected case")
        for row in [summary, *sales]:
            _need(tuple(row[k] for k in ("window", "feed", "micro")) == key, "Mixed cases")
        for row in (account, summary):
            _need(all(_number(row, k) == 0 for k in ("missing", "unresolved", "outstanding_debit")),
                  "Unresolved ledger")
            _need(_number(row, "sales") == len(sales), "Incomplete sale records")

        coins, months = defaultdict(D), defaultdict(D)
        net_by_exit, times = {}, {}
        for row in sales:
            exit_text, symbol = row["exit"], row["symbol"]
            stamp = datetime.fromisoformat(exit_text)
            _need(stamp.utcoffset() == timedelta(0) and stamp not in times,
                  "Missing UTC designation or duplicate exit")
            _need(symbol.strip() and row["decision"].strip(), "Missing sale identity")
            net = _number(row, "net")
            net_by_exit[exit_text] = net
            times[stamp] = row
            coins[symbol] += net
            months[exit_text[:7]] += net

        # PIP-388 check.py:153-164 records the best row even when the
        # economic deduction is zero. Its decision identifies the same exit.
        best = min(times.items(), key=lambda pair: (-net_by_exit[pair[1]["exit"]], pair[0]),
                   default=(None, None))[1]
        best_net = max(D(0), net_by_exit[best["exit"]]) if best else D(0)
        sale = best["exit"] if best_net > 0 else ""
        if best and (sale or summary["new_best_symbol"] or summary["new_best_decision"]):
            _need((summary["new_best_symbol"], summary["new_best_decision"]) ==
                  (best["symbol"], best["decision"]), "Best-sale identity mismatch")
        elif not best:
            _need(not summary["new_best_symbol"] and not summary["new_best_decision"],
                  "Unexpected best-sale identity")
        coin, month = _winner(coins), _winner(months)
        net = sum(net_by_exit.values(), D(0))
        cash = D(8) + net
        month_net = months.get(month, D(0))
        _need(_number(summary, "net") == net and _number(summary, "new_best") == best_net,
              "Reported net or sale deduction differs")
        _need(summary["best_month"] == month and _number(summary, "removed_month_net") == month_net
              and _number(summary, "no_month") == cash - month_net, "Month exclusion mismatch")
        for row in (account, summary):
            _need(_number(row, "cash") == cash and _number(row, "no_best") == cash - best_net,
                  "Cash or sale exclusion mismatch")
            _need(row["top"] == coin and _number(row, "no_asset") == cash - coins.get(coin, D(0)),
                  "Coin exclusion mismatch")
        output = {
            "whole": ("", list(sales)),
            "sale": (sale, [r for r in sales if r["exit"] != sale]),
            "coin": (coin, [r for r in sales if r["symbol"] != coin]),
            "month": (month, [r for r in sales if r["exit"][:7] != month]),
        }
        for name, field in (("whole", "cash"), ("sale", "no_best"), ("coin", "no_asset"),
                            ("month", "no_month")):
            remaining = sum((net_by_exit[r["exit"]] for r in output[name][1]), D(0))
            _need(D(8) + remaining == _number(summary, field), "Retained net mismatch")
        return output


def tests():
    key = dict(window="full", feed="kucoin", micro="200")

    def record(symbol, day, amount):
        return dict(key, symbol=symbol, decision=day + "T00:00Z", exit=day + "T01:00Z", net=amount)

    def fixture(rows, net, sale, coin, coin_net, month, month_net, winner):
        cash = D(8) + D(net)
        account = dict(key, missing="0", unresolved="0", outstanding_debit="0", sales=str(len(rows)),
                       cash=str(cash), top=coin, no_best=str(cash - D(sale)), no_asset=str(cash - D(coin_net)))
        summary = dict(account, net=net, new_best=sale, new_best_symbol=winner["symbol"] if winner else "",
                       new_best_decision=winner["decision"] if winner else "", best_month=month,
                       removed_month_net=month_net, no_month=str(cash - D(month_net)))
        return account, summary

    # The earliest exit wins a sale tie, despite its later position in this test list.
    x = record("ZZZ", "2025-08-02", ".03")
    y = record("AAA", "2025-09-01", ".03")
    rows = [y, x]
    a, s = fixture(rows, ".06", ".03", "AAA", ".03", "2025-08", ".03", x)
    scopes = select(a, rows, s)
    assert scopes["whole"] == ("", [y, x]) and scopes["whole"][1] is not rows
    assert scopes["sale"] == (x["exit"], [y]) and scopes["sale"][1][0] is y
    assert scopes["coin"] == ("AAA", [x]) and scopes["coin"][1][0] is x
    assert scopes["month"] == ("2025-08", [y])
    z = record("ZZZ", "2025-08-03", "-.04")
    w = record("AAA", "2025-09-02", "-.03")
    b, t = fixture([x, y, z, w], "-.01", ".03", "", "0", "", "0", x)
    out = select(b, [x, y, z, w], t)
    assert out["coin"] == out["month"] == ("", [x, y, z, w])
    assert out["sale"] == (x["exit"], [y, z, w])
    b, t = fixture([z], "-.04", "0", "", "0", "", "0", z)
    assert all(group == ("", [z]) for group in select(b, [z], t).values())
    b, t = fixture([], "0", "0", "", "0", "", "0", None)
    assert all(group == ("", []) for group in select(b, [], t).values())
    b, t = fixture([x], ".03", ".03", "ZZZ", ".03", "2025-08", ".03", x)
    assert all(not select(b, [x], t)[k][1] for k in ("sale", "coin", "month"))
    # Month is based on sale, not the signal, and tiny net differences survive.
    last = dict(y, decision="2025-08-31T23:00Z", net=".030000000000000001")
    b, t = fixture([x, last], ".060000000000000001", last["net"], "AAA", last["net"],
                   "2025-09", last["net"], last)
    assert select(b, [x, last], t)["month"] == ("2025-09", [x])
    count = 10
    for account, trades, summary in (
        (dict(a, sales="3"), rows, s), (dict(a, top="ZZZ"), rows, s),
        (dict(a, no_asset="8.04"), rows, s), (dict(a, no_best="8.04"), rows, s),
        (dict(a, missing="1"), rows, s), (dict(a, outstanding_debit=".000001"), rows, s),
        (a, rows, dict(s, unresolved="1")), (a, rows, dict(s, best_month="2025-09")),
        (a, rows, dict(s, new_best_decision=y["decision"])), (a, rows, dict(s, no_month="8")),
        (a, rows, dict(s, removed_month_net=".02")), (a, rows, dict(s, net=".04")),
        (a, [x, x], s), (a, [dict(y, net="NaN"), x], s), (a, [dict(y, net=""), x], s),
        (a, [dict(y, exit="2025-09-01T01:00"), x], s), (a, [dict(y, feed="binance"), x], s),
    ):
        try:
            select(account, trades, summary)
        except ValueError:
            count += 1
        else:
            raise AssertionError("Invalid omission evidence accepted")
    return count
