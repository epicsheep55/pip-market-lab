"""Reconcile a single archived lot. The gross figure precedes price adjustments."""
from decimal import Decimal, Inexact, InvalidOperation, localcontext


def _read(row, key):
    field = row.get(key)
    if type(field) is not str or not field.strip():
        raise ValueError("missing or non-text " + key)
    try:
        value = Decimal(field)
    except InvalidOperation as exc:
        raise ValueError("invalid " + key) from exc
    if not value.is_finite():
        raise ValueError("nonfinite " + key)
    return value


def split(row: dict[str, str]) -> dict[str, Decimal]:
    with localcontext() as ctx:
        ctx.prec = 80
        ctx.traps[Inexact] = True
        micro, q, buy, sell, debit, credit, net, gross = (
            _read(row, key) for key in "micro units buy sell debit credit net gross".split()
        )
        if micro < 0 or micro != micro.to_integral_value() or min(q, buy, sell) <= 0:
            raise ValueError("invalid fixed fee, quantity or price")
        fixed = micro / 1_000_000
        purchase = q * buy
        sale = q * sell
        buy_commission = purchase / 1000
        sell_commission = sale / 1000
        if debit != purchase + buy_commission + fixed:
            raise ValueError("buy debit does not reconcile")
        if credit != sale - sell_commission - fixed:
            raise ValueError("sale credit does not reconcile")
        if net != credit - debit:
            raise ValueError("reported net does not reconcile")
        # Both recorded prices already contain adverse adjustments and ticks.
        price_drag = gross - (sale - purchase)
        if price_drag < 0:
            raise ValueError("negative price drag")
        total = gross - net
        if total != buy_commission + sell_commission + 2 * fixed + price_drag:
            raise ValueError("expenses do not reconcile")
        return dict(buy_commission=buy_commission, sell_commission=sell_commission,
                    buy_fixed=fixed, sell_fixed=fixed, price_drag=price_drag, total=total)


def tests():
    row = dict(micro="200", units=".25", buy="2", sell="2.2",
               debit=".5007", credit=".54925", net=".04855", gross=".052")
    assert split(row) == dict(buy_commission=Decimal(".0005"),
                              sell_commission=Decimal(".00055"),
                              buy_fixed=Decimal(".0002"), sell_fixed=Decimal(".0002"),
                              price_drag=Decimal(".002"), total=Decimal(".00345"))
    loss = dict(row, micro="0", buy="2.2", sell="2", debit=".55055", credit=".4995",
                net="-.05105", gross="-.048")
    result = split(loss)
    assert result["total"] == Decimal(".00305") and result["price_drag"] == Decimal(".002")
    assert result["buy_fixed"] == result["sell_fixed"] == 0
    assert all(type(v) is Decimal for v in result.values())
    failures = [{k: v for k, v in row.items() if k != missing} for missing in row]
    failures.extend([
        dict(row, debit=".5009", net=".04835"),   # buy fixed charged twice
        dict(row, credit=".54905", net=".04835"),  # sale fixed charged twice
        dict(row, debit=".5006", credit=".54915"),  # net unchanged, legs wrong
        dict(row, net=".04854"), dict(row, gross=".04999"),
        dict(row, micro=""), dict(row, micro="-1"), dict(row, micro="1.5"),
        dict(row, units="0"), dict(row, sell="NaN"), dict(row, gross=None),
    ])
    for bad in failures:
        try:
            split(bad)
        except ValueError:
            continue
        raise AssertionError("invalid or incomplete lot accepted")
    return 4 + len(failures)
