"""PIP-431 hypothetical proceeds at one surviving close. No balance mutation."""
from decimal import Decimal, DecimalException, Inexact, localcontext


def _positive(value):
    return type(value) is Decimal and value.is_finite() and value > 0


def mark(close: Decimal, units: Decimal, rule: dict[str, Decimal], micro: int) -> Decimal:
    if not _positive(close) or not _positive(units):
        raise ValueError("missing or invalid close or quantity")
    if type(micro) is not int or micro < 0:
        raise ValueError("missing or invalid additional charge")
    required = ("tick", "step", "minimum", "maximum", "quote_min", "quote_max", "min_funds")
    if not isinstance(rule, dict) or not all(_positive(rule.get(k)) for k in required):
        raise ValueError("missing or invalid rule")
    tick, step = rule["tick"], rule["step"]
    try:
        with localcontext() as ctx:
            ctx.prec = 80
            ctx.traps[Inexact] = True
            if not rule["minimum"] <= units <= rule["maximum"] or units % step:
                raise ValueError("invalid base amount")
            price_before_tick = close * Decimal(".999")
            price = price_before_tick - price_before_tick % tick
            if price <= 0 or price % tick or not price <= price_before_tick < price + tick:
                raise ValueError("unusable adjusted price")
            # The price tick applies before multiplication. No quote_step
            # rounding is applied to gross value, commission or proceeds.
            gross = price * units
            if not max(rule["quote_min"], rule["min_funds"]) <= gross <= rule["quote_max"]:
                raise ValueError("gross value outside quote or funds limits")
            proceeds = gross - gross * Decimal(".001") - Decimal(micro) / 1000000
            if not _positive(proceeds):
                raise ValueError("nonpositive hypothetical proceeds")
            return proceeds
    except DecimalException as exc:
        raise ValueError("mark arithmetic cannot be verified exactly") from exc


def tests() -> int:
    d = Decimal
    rule = dict(tick=d(".025"), step=d(".05"), minimum=d(".25"), maximum=d(".5"),
                quote_min=d(".1"), quote_max=d("2"), min_funds=d(".1"), quote_step=d(".17"))
    close, units = d("2.04"), d(".25")
    gross = d(".50625")
    assert mark(close, units, rule, 0) == d(".50574375")
    assert mark(close, units, rule, 200) == d(".50554375")
    assert mark(close, d(".5"), rule, 0) == d("1.0114875")
    exact = dict(rule, quote_min=gross, quote_max=gross, min_funds=gross)
    assert mark(close, units, exact, 200) == d(".50554375")
    assert mark(d(1), units, dict(rule, tick=d(".001")), 0) == d(".24950025")
    assert mark(close, units, dict(rule, quote_step=d(10)), 0) == d(".50574375")
    bad = [
        (None, units, rule, 0), (d("NaN"), units, rule, 0), (d(0), units, rule, 0),
        (d(".025"), units, rule, 0), (close, None, rule, 0), (close, d(0), rule, 0),
        (close, d(".20"), rule, 0), (close, d(".55"), rule, 0),
        (close, d(".251"), rule, 0), (close, units, None, 0),
        (close, units, rule, None), (close, units, rule, True),
        (close, units, rule, -1), (close, units, rule, 506000),
    ]
    bad.extend((close, units, dict(rule, **change), 0) for change in (
        {"tick": d(0)}, {"step": d(-1)}, {"quote_min": d(".506251")},
        {"min_funds": d(".506251")}, {"quote_max": d(".506249")},
        {"maximum": d("Infinity")},
    ))
    bad.extend((close, units, {k: v for k, v in rule.items() if k != key}, 0)
               for key in ("tick", "step", "minimum", "maximum", "quote_min", "quote_max", "min_funds"))
    for args in bad:
        try:
            mark(*args)
        except ValueError:
            continue
        raise AssertionError("missing or unusable mark accepted")
    return 6 + len(bad)
