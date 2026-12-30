"""PIP-416 gross thresholds in whole micro-USDC. No quote or sizing inputs."""
from fractions import Fraction as F
from math import ceil, floor


def evaluate(c):
    p, e, x, r, cap, minimum = (
        c[k] for k in ("principal", "entry", "exit", "rent", "cap", "floor")
    )
    u, sol = c["usdc"], c["sol"]
    if any(type(n) is not int or n < 0 for n in (p, e, x, r, cap, minimum)) or p == 0:
        raise ValueError("positive principal and known nonnegative whole amounts required")
    if any(type(n) not in (int, F) or n <= 0 for n in (u, sol)):
        raise ValueError("positive exact rates required")
    unit = F(sol, 1000)
    v = min(F(u), F(1))
    debit = p * max(F(u), F(1))
    paid = debit + (r + e) * unit
    mark = F(97, 100) * p * v
    stop = F(17, 20) * paid
    recovery = F(19, 20) * debit
    need95 = ceil((recovery + (e + x) * unit) / v)
    opening = floor((stop + x * unit) / v) + 1

    # Check each adjacent whole return against its original inequality.
    assert (need95 - 1) * v - (e + x) * unit < recovery <= need95 * v - (e + x) * unit
    assert (opening - 1) * v - x * unit <= stop < opening * v - x * unit
    required = None
    if p * v < minimum:
        binding = "floor"
    elif paid > cap:
        binding = "cash"
    elif mark - x * unit <= stop:
        binding = "mark"
    else:
        required = max(need95, opening)
        binding = "tie" if need95 == opening else ("95" if need95 > opening else "stop")

        def passes(b):
            return (b * v - (e + x) * unit >= recovery and
                    min(b * v, mark) - x * unit > stop)

        assert passes(required) and not passes(required - 1)
    return dict(need95=need95, opening=opening, required=required,
                possible=required is not None, binding=binding)


def tests() -> int:
    c = dict(principal=425000, entry=0, exit=0, rent=0, cap=620000,
             floor=420000, usdc=F(1), sol=F(100))

    def case(**changes):
        return evaluate(dict(c, **changes))

    assert case() == dict(need95=403750, opening=361251, required=403750,
                          possible=True, binding="95")
    assert case(rent=499999)["binding"] == "tie"
    assert case(rent=500000) == dict(need95=403750, opening=403751, required=403751,
                                     possible=True, binding="stop")
    assert case(rent=599999)["required"] == 412250
    assert case(rent=600000) == dict(need95=403750, opening=412251, required=None,
                                     possible=False, binding="mark")
    assert case(principal=420000)["possible"]
    assert case(principal=420000, usdc=F(999999, 1000000))["binding"] == "floor"
    assert case(principal=620000)["possible"]
    assert case(principal=620000, entry=1)["binding"] == "cash"
    charged = dict(principal=500000, entry=20000, exit=10000, rent=1000)
    assert case(**charged) == dict(need95=478000, opening=427786, required=478000,
                                   possible=True, binding="95")
    assert case(**charged, usdc=F(9, 10)) == dict(need95=531112, opening=475317,
                                                required=531112, possible=True, binding="95")
    assert case(**charged, usdc=F(11, 10)) == dict(need95=525500, opening=470286,
                                                  required=525500, possible=True, binding="95")
    bad = [dict(entry=None), dict(exit=True), dict(rent=-1), dict(usdc=F(0)), dict(sol=None)]
    for change in bad:
        try:
            case(**change)
        except ValueError:
            continue
        raise AssertionError("unusable rate or charge accepted")
    return 12 + len(bad)
