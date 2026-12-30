"""Fictional price move. All accounting is in cents or agorot, no market/API access."""


def _ceil(n, d):
    return (n + d - 1) // d


def _first(predicate):
    """Least nonnegative integer satisfying a monotone predicate."""
    low, high = -1, 1
    while not predicate(high):
        high *= 2
    while low + 1 < high:
        mid = (low + high) // 2
        if predicate(mid):
            high = mid
        else:
            low = mid
    return high


def ticket(market, cents, variant="standard", exit_available=True):
    """Whole USD cents to one maximum ticket under the fixed fictional terms.

    US units are always thousandths of a share. IL units are whole shares.
    be_* require recovering the initial debit. positive_* require a cent more.
    """
    if type(market) is not str or type(variant) is not str or (market, variant) not in {
            ("US", "standard"), ("US", "whole"), ("IL", "standard"), ("IL", "single")}:
        raise ValueError("unsupported ticket type")
    if type(cents) is not int or not 0 < cents <= 10**12 or type(exit_available) is not bool:
        raise ValueError("positive integer USD cents and explicit exit availability required")
    us = market == "US"
    scale, buy_price, sell_price, minimum = (1000,10000,10070,5) if us else (1,2000,2014,100)
    step = 1000 if variant == "whole" else 1
    minimum_units = (10 if us else 2) if variant == "standard" else step

    def fee(gross):
        return max(minimum, _ceil(gross, 1000))

    def buy(units):
        gross = _ceil(units*buy_price, scale)
        local = gross + fee(gross)
        # 3.50 * 0.9975 agorot per cent delivered by the USD purchase.
        return local if us else _ceil(local*800,2793)

    def credit(gross):
        local = gross - fee(gross)
        if local < 0:
            raise ValueError("order would require extra funding to exit")
        return local if us else local*399//1400

    out = dict(market=market, budget=cents, variant=variant, status="ineligible", scale=scale,
               buy_price=buy_price, assumed_sell=sell_price, min_units=minimum_units,
               min_budget=buy(minimum_units), units=0, idle=cents, debit=None,
               recovery=None, net=None, buy_gross=None, sell_gross=None, buy_fee=None,
               sell_fee=None, be_gross=None, be_price=None, positive_gross=None, positive_price=None)
    if cents < out["min_budget"]:
        return out
    units = step * (_first(lambda n: buy(n*step) > cents) - 1)
    gross_buy = _ceil(units*buy_price,scale)
    debit = buy(units)
    out.update(status="open", units=units, buy_gross=gross_buy, buy_fee=fee(gross_buy),
               debit=debit, idle=cents-debit)
    if not exit_available:
        return out
    gross_sell = units*sell_price//scale
    recovery = credit(gross_sell)
    net = recovery-debit
    out.update(status="gain" if net>0 else "loss" if net<0 else "flat",
               recovery=recovery, sell_gross=gross_sell, sell_fee=fee(gross_sell), net=net)
    for key, target in (("be",debit),("positive",debit+1)):
        proceeds = _first(lambda g: g >= minimum and credit(g) >= target)
        # floor(units * price / scale) >= proceeds iff price >= proceeds * scale / units.
        out[key+"_gross"] = proceeds
        out[key+"_price"] = _ceil(proceeds*scale, units)
    return out


def _fixed(n, places):
    if n is None:
        return None
    sign = "-" if n < 0 else ""
    whole, part = divmod(abs(n),10**places)
    return sign + str(whole) + ("." + str(part).zfill(places) if places else "")


def table():
    examples = [
        ("us-fraction-8","US",800,"standard","The minimum commission applies on each side."),
        ("il-whole-8","IL",800,"standard","Two shares required. Funds stay in USD. No fees or sale."),
        ("il-single-8","IL",800,"single","Diagnostic only. Lowering the assumed minimum to one share still leaves a loss."),
        ("us-fraction-40000","US",4000000,"standard","Same commission schedule. Percentage charges replace the minimum."),
        ("il-whole-40000","IL",4000000,"standard","The same haircut applies to each conversion. The price rise still falls short.")
    ]
    rows=[]
    for name, market, budget, variant, note in examples:
        t=ticket(market,budget,variant)
        us=market=="US"
        quote, shares=(2,3) if us else (0,0)
        rows.append(dict(id=name,market=market,budget_usd=_fixed(budget,2),status=t["status"],
                         shares=_fixed(t["units"],shares),unit="USD" if us else "agorot",
                         buy_price=_fixed(t["buy_price"],quote),sell_price=_fixed(t["assumed_sell"],quote),
                         min_shares=_fixed(t["min_units"],shares),debit_usd=_fixed(t["debit"],2),
                         recovery_usd=_fixed(t["recovery"],2),net_usd=_fixed(t["net"],2),
                         break_even_price=_fixed(t["be_price"],quote),break_even_gross=_fixed(t["be_gross"],quote),
                         min_budget_usd=_fixed(t["min_budget"],2),note=note))
    return rows
