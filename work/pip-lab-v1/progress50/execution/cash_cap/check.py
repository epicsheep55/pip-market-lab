"""Synthetic cash and whole-lot constraints only, in dollars."""
from decimal import Decimal as D, getcontext

getcontext().prec = 50


def cap(cash):
    return min(D(cash) / 10, D(".62"), D(".82"))


def principal(cash, extra, lot):
    budget = cap(cash) - D(extra)
    count = budget // (D(lot) * D("1.001"))
    return count * D(lot)


if __name__ == "__main__":
    assert __debug__
    tests = 0
    for cash, expected in [("8", ".62"), ("6.21", ".62"),
                           ("6.20", ".62"), ("6.19", ".619")]:
        assert cap(cash) == D(expected)
        tests += 1
    for extra, threshold in [("0", "4.2042"), (".0002", "4.2062"),
                             (".00031", "4.2073"), (".0031", "4.2352")]:
        for delta, expected in [("0", ".42"), ("-.0001", ".41")]:
            cash = D(threshold) + D(delta)
            assert principal(cash, extra, ".01") == D(expected)
            tests += 1
    for cash, expected in [("4.21", ".418"), ("4.29429", ".429")]:
        assert principal(cash, "0", ".011") == D(expected)
        tests += 1
    print(f"{tests}/14 checks passed")
