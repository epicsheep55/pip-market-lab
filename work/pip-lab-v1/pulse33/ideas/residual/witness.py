"""Exact artificial flat-price illustration. No market observations or broker data."""
from fractions import Fraction as Q
import json


def witness():
    if not __debug__:
        raise RuntimeError("Requires assertions")
    balance, n, rate = Q(8), 4, Q(5,10000)
    ask = balance/n
    assert Q(1,4) <= ask < 25

    # Four fractional tickets, each bought and sold at the same unit price.
    gross = ask/(1+rate)
    assert gross > Q(1,4) and n*gross*(1+rate) == balance
    returned = n*gross*(1-rate)
    assert returned == Q(15992,2001) and balance-returned == Q(16,2001)

    # Remove the minimum. The buy side alone fits, but the exit cannot settle.
    flat = Q(1)
    fixed_gross = (ask-flat)/(1+rate)
    assert fixed_gross > 0 and n*(fixed_gross*(1+rate)+flat) == balance
    short = n*(flat-fixed_gross*(1-rate))
    assert short == Q(8,2001) > 0
    # Even scaling all four down leaves no solvent positive allocation.
    # For any total principal P>0 the cash after both legs would be
    # balance - 2*n*flat - 2*rate*P. Its intercept is zero and slope negative.
    assert balance-2*n*flat == 0 and -2*rate < 0
    return {
        "artificial":{"buy_principal_each":str(gross),"settled_cash":str(returned),
                      "loss":str(balance-returned),"fills":2*n},
        "minimum_25":{"request_each":str(ask),"fills":0,"settled_cash":str(balance)},
        "fixed_1_no_minimum":{"buy_principal_each":str(fixed_gross),
                              "would_lack_on_exit":str(short),"settled_cash":None,
                              "status":"unfunded liquidation"}
    }


if __name__ == "__main__":
    print(json.dumps(witness(),indent=2))
