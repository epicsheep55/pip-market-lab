"""Independent PIP-32 arithmetic on specified synthetic unit prices. No engine imports."""
from fractions import Fraction
from pathlib import Path
import argparse
import json

ROOT = Path(__file__).resolve().parent
M = 1_000_000
MIN = 5*M
CHARGES = [(20,0), (50,0), (20,50_000)]


def up(x):
    return -(-x.numerator//x.denominator)


def fee(gross, bps, fixed):
    return up(Fraction(gross*bps, 10_000)) + fixed


def debit(quantity, bps, fixed):
    # At $100 a 10^-8 token tick has a value of exactly a microdollar.
    return quantity + fee(quantity, bps, fixed)


def bid(budget, bps, fixed):
    # Search an integer monotone order cost, avoiding the simulator's sizing logic.
    lo, hi = 0, budget
    while lo < hi:
        mid = (lo+hi+1)//2
        if debit(mid,bps,fixed) <= budget:
            lo = mid
        else:
            hi = mid - 1
    return lo if lo*85//100 >= MIN else 0


def receipt(q, multiplier, bps, fixed):
    gross = (q*multiplier).__floor__()
    if gross < MIN:
        return gross, None
    return gross, gross-fee(gross,bps,fixed)


def ticket(keep, bps, fixed):
    # Any smaller quantity fails the actual gross exit threshold.
    quantity = up(Fraction(MIN,1)/keep)
    result = debit(quantity,bps,fixed)
    assert bid(result,bps,fixed)*keep >= MIN > bid(result-1,bps,fixed)*keep
    return result


def principal(net_needed, bps, fixed):
    # Net profit is upper-bounded by unrounded cash flows. Rounding can create
    # one-microdollar reversals, so scan from this lower bound, do not bisect profit.
    k = Fraction(11,10)
    f = Fraction(bps,10_000)
    q0 = up((net_needed+2*fixed) / (k*(1-f)-(1+f)))
    for q in range(q0, q0+200):
        spend = debit(q,bps,fixed)
        gross, cash = receipt(q, k, bps, fixed)
        if cash-spend >= net_needed:
            assert bid(spend,bps,fixed) == q
            assert bid(spend-1,bps,fixed) < q
            return spend
    raise AssertionError("unresolved rounding")


def calculations():
    fee_cases = []
    rows = []
    for bps, fixed in CHARGES:
        m = ticket(Fraction(17,20), bps, fixed)
        gap = ticket(Fraction(1,2), bps, fixed)
        need = 2*m
        entry = principal(need,bps,fixed)
        full = principal(16*M,bps,fixed)
        assert entry < full < 200*M  # Earning 10% here cannot set a new $1,000 high.
        fee_cases.append(dict(bps=bps, fixed=fixed, buffered_ticket=m,
                              fresh_needed=need, half_gap_ticket=gap,
                              ceiling_at_1000_for_min_restart_after_10pct=900*M-entry,
                              ceiling_at_1000_for_8_restart_after_10pct=900*M-full))
        for peak, g in [(100*M,50*M),(1_000*M,100*M)]:
            core = peak-g
            for pct in (100,90,80):
                locked = core*pct//100
                surplus = core-locked
                q = bid(surplus,bps,fixed)
                if q:
                    cost = debit(q,bps,fixed)
                    gross, sale = receipt(q,Fraction(1,2),bps,fixed)
                    idle = surplus-cost
                    marked = locked+idle+gross-fee(gross,bps,fixed)
                    settled = locked+idle+sale if sale is not None else None
                    _, gain = receipt(q,Fraction(11,10),bps,fixed)
                    fresh = gain-cost
                    # A round trip after the drawdown starts with only cleared cash.
                    after = settled-locked if settled is not None else 0
                    q2 = bid(after,bps,fixed)
                    if q2:
                        _, recovery = receipt(q2,Fraction(2),bps,fixed)
                        cash_after_recovery = after+recovery-debit(q2,bps,fixed)
                        assert cash_after_recovery < surplus
                    else:
                        cash_after_recovery = None
                else:
                    gross, sale, cash_after_recovery = None, None, None
                    marked = settled = core
                    fresh = 0
                # The separate +10% challenge assumes an intact operating basis.
                candidate = min(8*M, fresh//2) if core*10 > 7*peak else 0
                valid_amount = candidate if candidate >= m else 0
                assert bid(min(820_000,core//10,surplus),bps,fixed)==0
                rows.append(dict(peak=peak, growth=g, core=core, pct=pct, locked=locked, surplus=surplus,
                    bps=bps, fixed=fixed, eligible_order=bool(q), cap_permits=False,
                    max_lock_for_ticket=core-m, max_lock_for_half_gap=core-gap,
                    simultaneous_gap_gross=gross, simultaneous_sale=sale, marked_after_both=marked,
                    settled_after_both=settled, halted=10*marked <= 7*peak,
                    surplus_after_one_subsequent_doubling=cash_after_recovery,
                    one_clean_10pct_net=fresh, conditional_restart_from_one_clean_10pct=valid_amount))
    assert len(rows)==18
    assert fee_cases[0]['buffered_ticket']==5_894_118
    assert fee_cases[0]['half_gap_ticket']==10_020_000
    assert rows[1]["eligible_order"] is False
    assert rows[2]["simultaneous_gap_gross"]==4_990_019 and rows[2]["simultaneous_sale"] is None
    assert all(r["halted"] == (r["peak"]==100*M) for r in rows)
    assert rows[4]["conditional_restart_from_one_clean_10pct"] == 0
    assert rows[5]["conditional_restart_from_one_clean_10pct"] == 8*M
    # Higher prior unrealized peak can make a primary stress breach the same 30% trigger.
    high_peak = 1_200*M
    drawdown_floor = high_peak*7//10
    assert rows[5]["marked_after_both"] <= drawdown_floor < rows[4]["marked_after_both"]
    overlap = rows[5]["one_clean_10pct_net"]
    assert overlap >= 16*M
    # A previous $8 seed consumed half a previous $16 gain.
    # The $8 still left is not fresh after the next failure.
    residual = 16*M - 8*M
    fresh = 4*M
    stale = (fresh+residual)//2
    correct = fresh//2
    assert stale >= fee_cases[0]["buffered_ticket"] > correct
    return dict(units="integer microdollars, except bps and pct. All examples are synthetic.",
                charges=fee_cases, rows=rows,
                prior_peak_stress=dict(settled_high=1000*M, marked_high=high_peak,
                                       halt_level=drawdown_floor, locked_720_halts=True,
                                       locked_810_halts=False),
                stale_open=dict(position_opened_before_failure=True, sale_after_failure_net=overlap,
                                eligible=0),
                stale_after_second_loss=dict(prior_left=residual, new_income=fresh,
                                             naive=stale, eligible=correct))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("run without -O")
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    out = (json.dumps(calculations(), indent=2, sort_keys=True)+"\n").encode()
    path = ROOT/"arithmetic.json"
    if parser.parse_args().write:
        path.write_bytes(out)
    assert path.read_bytes() == out
    print("PASS independent thresholds, 18 exposure rows, failed exits and stale income")

