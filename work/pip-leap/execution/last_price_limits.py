"""Synthetic arithmetic only. No files, services, accounts or observations are read."""
from fractions import Fraction as Q
from math import ceil

C = Q(".82")
START, END = 10_000, 10_001                 # one-cent price ticks
FEE = Q(".001")                              # hypothetical quote fee per side
FIXED = Q(".006129")                         # separate fee-only illustration


def pnl(ask, bid, fee=0, fixed=0):
    if ask <= 0 or bid < 0 or not 0 <= fee < 1 or not 0 <= fixed < C:
        raise ValueError("bad synthetic input")
    return (C - fixed) * Q(bid, ask) * (1-fee) / (1+fee) - C


def first_tick(ask, fee=0, fixed=0):
    return ceil(ask*C*(1+fee)/((C-fixed)*(1-fee)))


def run():
    # Both end books include the identical last. Either terminal trade can print at a touch.
    win, loss = pnl(START, END), pnl(START, 9_998)
    assert win == Q(".000082") and loss == Q("-.000164")
    for n in range(37):
        bids = [END]*n + [9_998]*(36-n)
        assert sum(pnl(START,b) > 0 for b in bids) == n
        assert all(pnl(START,b,FEE) < 0 for b in bids)
    assert pnl(START,END,Q(1,20_001)) == 0
    for a in range(START,START+10):
        for b in range(END-10,END+1):
            assert pnl(a,b,FEE) <= pnl(START,END,FEE)
    for fee, fixed, tick in [(FEE,0,10_021), (0,FIXED,10_076)]:
        assert first_tick(START, fee, fixed) == tick
        assert pnl(START,tick-1,fee,fixed) < 0 <= pnl(START,tick,fee,fixed)
    assert pnl(START,END,0,FIXED) == Q("-.0060476129")
    assert pnl(START,10_025,FEE) > 0 > pnl(START,9_975,FEE)
    proceeds = Q(".0001")*Q("100.01") + Q(".0081")*Q("99.8")
    assert proceeds == Q(".818381") and proceeds < C < C+win
    assert Q(END,10100)-1 < 0 < Q(END,START)-1
    assert Q(9999,9900)-1 > 0 > Q(9999,START)-1
    assert 35*win - C/100 == Q("-.00533")
    assert C*Q("0.85") < Q("0.70")

    print("# What can one last-price tick establish?\n")
    print("Synthetic examples only. No market records enter the calculation. "
          "The ticket is $0.82. Prices have a $0.01 tick. Each example assumes "
          "full depth and divisible units except where stated.\n")
    print("## Same public move, different cash outcomes\n")
    print("Both paths start at a $99.99 bid and $100 ask with a $100 last. "
          "Both end with a $100.01 last. The first print can be at the ask. "
          "The second can be at either side of the book.\n")
    print("|Ending bid / ask|Gross change USD|Change after 0.1% each side USD|")
    print("|---|---:|---:|")
    for b,a in [(10001,10002),(9998,10001)]:
        print(f"|{b/100:.2f} / {a/100:.2f}|{float(pnl(START,b)):+.8f}|"
              f"{float(pnl(START,b,FEE)):+.8f}|")
    print("\nAcross 36 separate, otherwise identical one-tick-up windows, any count "
          "from 0 through 36 gross winners can be constructed by combining these two books. "
          "The examples are possibilities, not estimates of performance.\n")
    print("## A conditional upper bound\n")
    print("If the first last L₀ and second last L₁ each lie inside their matching book, "
          "the entry ask A ≥ L₀ and exit bid B ≤ L₁. Then B/A ≤ L₁/L₀. This is an upper "
          "bound on a buy-then-sell gross multiplier. A flat or falling last precludes "
          "a positive gross result under these conditions. An uptick does not assure one.\n")
    print("With equal quote-currency fee f per side and no other cost, ending cash is "
          "$0.82 × (B/A) × (1−f)/(1+f). Even the best synchronized book for a $100 to "
          "$100.01 move needs f ≤ 1/20,001, about 0.50 basis points per side, to avoid "
          "a loss. At 0.1% per side the first break-even cent tick is $100.21.\n")
    print("Separately, reserving $0.006129 of fixed round-trip fees leaves $0.813871 "
          "principal. The favorable one-tick case loses $0.0060476129. The first "
          "break-even tick is $100.76. These are assumed cost examples, not venue terms.\n")
    print("## Where the bound stops applying\n")
    print(f"- A last trade can be stale. If both prints were $100, a later bid of $100.25 "
          f"or $99.75 after the book changes gives respectively "
          f"{float(pnl(START,10025,FEE)):+.8f} or {float(pnl(START,9975,FEE)):+.8f} USD "
          "after the assumed proportional fees. Neither bid is established by the prints.")
    print("- A bid for 0.0001 unit at $100.01 and the other 0.0081 at $99.80 returns "
          "$0.818381 before fees. A top bid alone cannot establish size coverage.")
    print("- A nominal $0.82 position at 85% of entry is worth $0.697. A hypothetical "
          "$0.70 minimum could block the sale even when entry was large enough.")
    print("- With the rolling comparison price changing from $100 to $101, the daily "
          "statistic moves from zero to −0.9802% despite a last-price gain of +0.01%. "
          "A change to the daily statistic alone cannot identify an interval return.")
    print("- Thirty-six consecutive price levels make 35 changes. Thirty-six separate "
          "paired windows could supply 36 changes. Neither count supplies fills, distinct "
          "capital allocations, or independent trials.")
    print("\nReport last-to-last moves in their own units. Leave execution returns "
          "unmeasured unless matching clocks, asset and venue identity, lot and notional "
          "limits, depth for both legs, fees, account state and sale proceeds are available. "
          "Run last_price_limits.py to recheck the examples.")


if __name__ == "__main__":
    run()
