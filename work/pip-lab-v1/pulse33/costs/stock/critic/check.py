"""Independent fixed-dollar ticket arithmetic. No source reads or writes."""
from decimal import Decimal
from fractions import Fraction as F


def _legs(ticket):
    prices = [ticket[k] for k in ("entry_bid", "entry_ask", "exit_bid", "exit_ask")]
    if not all(type(v) is Decimal and v.is_finite() and v > 0 for v in prices):
        raise ValueError("positive Decimal prices required")
    bid, ask, later, offered = map(F, prices)
    for low, high in ((bid, ask), (later, offered)):
        if high <= low or (high-low)*20000 > 25*(high+low):
            raise ValueError("ineligible quote width")
    shares = 1 / ask
    mid = shares * (later + offered - bid - ask) / 2
    buy_half = shares * (ask - bid) / 2
    sell_half = shares * (offered - later) / 2
    credit = shares * later
    assert mid - buy_half - sell_half == credit - 1
    return ticket["day"], credit, mid, buy_half, sell_half


def _average(values):
    return sum(values, F(0)) / len(values) if values else None


def _root(legs):
    if not legs:
        return None
    # The fee rate equates both cash legs, each scaled by its own notional.
    gross = _average([x[1] for x in legs])
    rate = (gross - 1) / (gross + 1)
    epsilon = F(1, 10**12)
    for i in (-1, 0, 1):
        r = rate + epsilon * i
        net = gross * (1-r) - (1+r)
        assert (net > 0) - (net < 0) == -i
    return rate * 10000


def _build(tickets, bp):
    legs = [_legs(x) for x in tickets]
    if len(set(x[0] for x in legs)) != len(legs):
        raise ValueError("repeated session")
    r = F(bp, 10000)
    costs = [r + r * x[1] for x in legs]
    net = [x[2] - x[3] - x[4] - c for x, c in zip(legs, costs)]
    order = sorted(range(len(legs)), key=lambda i: (-net[i], legs[i][0]))
    return legs, costs, net, order


def calculate(tickets):
    """Matched means and counts only. No full-window totals for a partial sample."""
    report = {}
    for bp in (0, 5, 20):
        legs, costs, net, order = _build(tickets, bp)
        retained = order[1:]
        report[str(bp)] = dict(
            positive=sum(x > 0 for x in net), flat=sum(x == 0 for x in net),
            negative=sum(x < 0 for x in net),
            best_day=legs[order[0]][0] if order else None,
            mean_net=_average(net), mean_cost=_average(costs),
            mean_without_best=_average([net[i] for i in retained]),
            break_even_bps=_root(legs),
            break_even_without_best_bps=_root([legs[i] for i in retained]),
        )
    return report


def tails(tickets):
    """Complete-sample aggregates only. No day, price or individual record output."""
    if len(tickets) != 20:
        return None
    out = {}
    for bp in (0, 5, 20):
        legs, costs, net, order = _build(tickets, bp)
        ordered = [net[i] for i in order]
        wins = [v for v in ordered if v > 0]
        total = sum(wins, F(0))
        variants = {}
        for name, values in (("all", ordered), ("without_best", ordered[1:]),
                            ("without_worst", ordered[:-1]), ("without_both", ordered[1:-1])):
            variants[name] = dict(n=len(values), positive=sum(v > 0 for v in values),
                                  net=sum(values, F(0)))
        out[str(bp)] = dict(
            variants=variants,
            positive_count=len(wins), positive_total=total,
            top_one_count=min(1, len(wins)), top_three_count=min(3, len(wins)),
            top_one_share=wins[0]/total if wins else None,
            top_three_share=sum(wins[:3])/total if wins else None,
            removals_to_nonpositive=next(i for i in range(21) if sum(ordered[i:], F(0)) <= 0),
            midpoint=sum(x[2] for x in legs),
            entry_half=sum(x[3] for x in legs),
            exit_half=sum(x[4] for x in legs),
            commissions=sum(costs),
        )
    return out


def tests():
    """Fictional boundary fixtures. Returns a count of test scenarios."""
    def row(i, ask, sold, bid=None, offered=None):
        return dict(day=f"synthetic-{i:02d}", entry_ask=Decimal(ask), exit_bid=Decimal(sold),
                    entry_bid=Decimal(ask)-Decimal("0.01") if bid is None else Decimal(bid),
                    exit_ask=Decimal(sold)+Decimal("0.01") if offered is None else Decimal(offered))

    zeros = calculate([])
    assert all(r["mean_net"] is None and r["best_day"] is None
               and r["break_even_bps"] is None for r in zeros.values())
    count = 1
    unchanged = row(1, "1001", "999.5", "999", "1000.5")
    assert _legs(unchanged)[2:] == (0, F(1,1001), F(1,2002))
    assert calculate([unchanged])["0"]["mean_net"] == -F(3,2002)
    count += 1
    up = row(1, "1001", "1000", "999", "1002")
    assert _legs(up)[2] > 0 and calculate([up])["0"]["mean_net"] < 0
    count += 1
    gain = calculate([row(1, "1000", "2000", "999", "2001")])["5"]
    assert gain["mean_cost"] == F(3,2000) and gain["mean_net"] == F(1997,2000)
    assert gain["mean_without_best"] is None and gain["break_even_without_best_bps"] is None
    count += 1
    for sold, kind in (("500.9999", "negative"), ("501", "flat"), ("501.0001", "positive")):
        r = calculate([row(1, "499", sold)])["20"]
        assert r[kind] == 1 and (r["break_even_bps"] == 20) == (kind == "flat")
        count += 1
    lossy = calculate([row(1, "1001", "999")])
    assert all(r["break_even_bps"] == -10 for r in lossy.values())
    count += 1
    tied = calculate([row(1, "1000", "1010"), row(2, "2000", "2020"), row(3, "1000", "986")])
    assert all(r["best_day"] == "synthetic-01" for r in tied.values())
    assert tied["0"]["mean_net"] > 0 and tied["0"]["mean_without_best"] < 0
    count += 1
    sample = [row(i, "1000", "999") for i in range(19)] + [row(19, "1000", "1020")]
    t = tails(sample)
    assert t["0"]["top_one_share"] == 1 and t["0"]["removals_to_nonpositive"] == 1
    assert t["0"]["variants"]["without_best"]["net"] == -F(19,1000)
    assert t["5"]["removals_to_nonpositive"] == 0
    assert tails(sample[:-1]) is None
    count += 1
    assert tails([row(i, "1000", "1000") for i in range(20)])["0"]["top_one_share"] is None
    count += 1
    for malformed in ([up, up], [row(1, "1000", "1000", "1002")],
                      [row(1, "1000", "1000", "1000")], [row(1, "1000", "1000", "999", "1000")],
                      [row(1, "1000", "1000", "990")], [row(1, "1000", "NaN")]):
        try:
            calculate(malformed)
        except ValueError:
            count += 1
        else:
            raise AssertionError("malformed synthetic input accepted")
    return count
