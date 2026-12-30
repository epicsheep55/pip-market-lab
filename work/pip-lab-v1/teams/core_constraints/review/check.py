"""Offline independent PIP-42 check. All integral monetary figures are millionths."""
from dataclasses import dataclass
from fractions import Fraction as Q
from hashlib import sha256
import json
from math import ceil, floor
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
U = 10**6
MIN = 5 * U
FIRST = ceil(Q(MIN * 100, 85))
PEAKS = [Q(1), Q(6, 5)]


def available(cash, locked, basis, realized, net_at_loss, peak_at_loss,
              *, lock_added=0, spent=0, committed=0, age=28):
    """One cycle after the failed Growth stake. No gross proceeds as income."""
    if age < 28 or cash is None:
        return 0
    excess_cash = cash-locked-basis-committed
    new_net = realized-net_at_loss-lock_added-spent
    above_peak = realized-peak_at_loss-lock_added-spent
    return max(0, min(excess_cash, new_net, above_peak))


@dataclass(frozen=True)
class Fees:
    d: int  # 1/d proportional fee
    fixed: int

    def fee(self, gross):
        return ceil(Q(gross, self.d)) + self.fixed

    def debit(self, units):
        return units + self.fee(units)

    def order(self, budget, factor=Q(11, 10)):
        # Binary search by debit, never by profit. A quantity tick costs one
        # millionth of a dollar before fees at the synthetic $100 entry.
        lo, hi = 0, budget + 1
        while hi - lo > 1:
            mid = (hi + lo) // 2
            if self.debit(mid) <= budget:
                lo = mid
            else:
                hi = mid
        if 85 * lo < 100 * MIN:
            return dict(state="no_entry", debit=0, net=None, mark=None, pnl=None)
        debit = self.debit(lo)
        assert debit <= budget < self.debit(lo+1)
        left = budget - debit
        assert left <= 1
        details = dict(units=lo, buy_fee=self.fee(lo), debit=debit, left=left)
        if factor is None:
            return dict(state="unpriced", **details, gross=None, net=None,
                        sell_fee=None, mark=None, pnl=None)
        gross = floor(factor * lo)
        mark = max(0, gross - self.fee(gross))
        if gross < MIN:
            return dict(state="below_minimum", **details, gross=gross, net=None,
                        sell_fee=None, mark=mark, pnl=None)
        assert debit + left == budget
        assert gross - self.fee(gross) + left == budget + mark - debit
        return dict(state="sold", **details, gross=gross, net=mark,
                    sell_fee=self.fee(gross), mark=mark, pnl=mark-debit)

    def inverse(self):
        # Along each class modulo 10*d, a single +10% gain adds precisely
        # d-21 to after-cost profit, including the two upward-rounded fees.
        period, diff = 10*self.d, self.d - 21
        ticket = self.debit(FIRST)
        assert self.order(ticket-1)["state"] == "no_entry"
        assert self.order(ticket, Q(85, 100))["gross"] == MIN
        assert self.order(ticket+1, Q(85, 100))["state"] == "sold"
        assert min(820000, 8*U//10) < ticket and 820000 < MIN < ticket <= 8*U

        def net(q):
            gross = q * 11 // 10
            return gross - self.fee(gross) - self.debit(q)

        best = []
        for origin in range(FIRST, FIRST + period):
            assert net(origin + period) - net(origin) == diff > 0
            steps = max(0, ceil(Q(2*ticket - net(origin), diff)))
            q = origin + steps * period
            assert net(q) >= 2*ticket
            assert q-period < FIRST or net(q-period) < 2*ticket
            best.append(q)
        quantity = min(best)
        b = self.debit(quantity)
        near = [self.order(b + delta)["pnl"] for delta in (-1, 0, 1)]
        assert near[0] < 2*ticket == near[1] <= near[2] < 16*U
        # A full loss must leave F > 0.7*k*H after losing both G and B.
        g = 16*U+1
        peaks = {}
        for k in PEAKS:
            danger = Q(7, 10)*k
            h = floor((g+b)/(1-danger)) + 1
            room = lambda t: (t-g-b) - t*danger
            assert room(h-1) <= 0 < room(h) < room(h+1)
            assert h-g-b > 0 and g < h and h-g+near[1] < h
            lattice = ceil(Q(h, k.denominator)) * k.denominator
            assert room(lattice-k.denominator) <= 0 < room(lattice)
            assert (lattice*k).denominator == 1
            peaks[str(k)] = dict(min_h=h, min_g=g, implied_floor=h-g-b,
                strict_margin_micro=str(room(h)), previous_margin_micro=str(room(h-1)),
                min_h_with_integer_mark=lattice)
        assert Q(7,10)*Q(10,7) == 1
        assert [10*(70*U+i) > 7*(100*U) for i in (-1,0,1)] == [False,False,True]
        a = Q(self.d-1, self.d+1)
        down, up = a/2, a*Q(11,10)
        limit = (1-1/up)/(1-down)
        assert up*(1-limit*(1-down)) == 1 and down*up < 1
        assert up*(1-(1-Q(1,ticket))*(1-down)) < 1
        return dict(ticket=ticket, profit_needed=2*ticket, quantity=quantity,
                    working_cash=b, residue_classes=period, profit_step=diff,
                    profit_at_adjacent_budgets=near, peaks=peaks,
                    maximum_actual_fraction_exposed_exclusive=str(limit),
                    down_then_up_multiplier_ceiling=str(down*up))

    def path(self, h, g, b, k, percent, missing=False):
        lock = h-g-b
        barrier = k*h*Q(7,10)
        assert lock > 0 and h > barrier and g > 16*U
        stake = b*percent//100
        pre = None if not stake else self.order(stake, None if missing else Q(1,2))
        cash = h-g-(pre["debit"] if pre else 0)
        assert cash >= lock
        result = dict(h=h, g=g, b=b, peak_ratio=str(k), pct=percent, lock=lock,
                      barrier=int(barrier), survives_combined_zero=lock>barrier,
                      cash_pending_sale=cash, exposure=pre, active_credit=0,
                      next_sale=None, can_set_aside_minimum=False)
        if pre and pre["net"] is None:
            return dict(**result, state=pre["state"])
        cash += pre["net"] if pre else 0
        deficit = b-(cash-lock)
        assert deficit >= 0 and cash == h-g-deficit
        result.update(cash_after_shock=cash, deficit=deficit)
        if cash <= barrier:
            return dict(**result, state="halt")
        after = self.order(cash-lock)
        assert after["state"] == "sold" and cash-after["debit"] >= lock
        settled = cash+after["pnl"]
        assert settled == cash-after["debit"]+after["net"] < h
        # No lock increase arises and no pre-failure sale gain is credited.
        realized = after["pnl"]-deficit
        credit = available(settled,lock,b,realized,-deficit,0)
        assert credit == max(0,realized)
        assert available(settled,lock,b,realized,-deficit,0,age=27)==0
        eligible = min(credit//2, 8*U)
        ticket = self.debit(FIRST)
        meets = eligible >= ticket
        reset = None
        if meets:
            assert settled-ticket >= lock+b+ticket
            assert settled-ticket > barrier
            reset = available(settled-ticket,lock,b,realized,realized,realized)
            assert reset == 0
        result.update(active_credit=credit, next_sale=after, settled=settled,
                      can_set_aside_minimum=meets, funding_limit=eligible,
                      after_lost_minimum=settled-ticket if meets else None,
                      new_credit_after_loss=reset)
        return dict(**result, state="settled")

    def challenges(self):
        ticket = self.debit(FIRST)
        paths = []
        for k in PEAKS:
            sample = self.path(500*U,20*U,125*U,k,0)
            assert sample["survives_combined_zero"] == (k==1)
            assert sample["can_set_aside_minimum"] == (self.d==500)
            paths.append(sample)
            for pct in (0,5,10,100):
                case = self.path(1000*U,100*U,180*U,k,pct)
                assert case["can_set_aside_minimum"] == (pct==0)
                assert (case["state"]=="below_minimum") == (pct==5)
                assert (case["state"]=="halt") == (pct==100 and k>1)
                paths.append(case)
            unknown = self.path(1000*U,100*U,180*U,k,100,True)
            assert unknown["state"]=="unpriced" and unknown["next_sale"] is None
            paths.append(unknown)
        b = 180*U
        flat = self.order(b,Q(1))["pnl"]
        stale = self.order(b)["pnl"]
        assert flat < 0 and stale >= 2*ticket
        # A profitable sale simultaneous with failure establishes the new baseline.
        stale_credit = available(900*U+stale,720*U,b,stale,stale,stale)
        assert 900*U+stale < 1000*U and stale_credit == 0
        balance = 900*U+2*ticket
        assert available(balance,720*U,b,2*ticket,0,0) == 2*ticket
        for extra in ({"committed":1},{"spent":1},{"lock_added":1}):
            assert available(balance,720*U,b,2*ticket,0,0,**extra) == 2*ticket-1
        assert available(None,720*U,b,2*ticket,0,0) == 0
        sale_min = self.debit(10*U)
        assert [self.order(sale_min+i,Q(1,2))["state"] for i in (-1,0,1)] == [
            "below_minimum","sold","sold"]
        return dict(scenarios=paths, minimum_for_half_gap=sale_min,
                    flat_pnl=flat, idle_pnl=0, simultaneous_pnl=stale,
                    simultaneous_credit=stale_credit, real_restarts=0)


def evidence():
    data = {"unit":"microdollar except explicit ratios, dates, counts and units"}
    for label, fees in [("base",Fees(500,0)), ("stress",Fees(200,50000))]:
        data[label] = dict(**fees.inverse(), **fees.challenges())
    return json.dumps(data,indent=2,sort_keys=True)+"\n"


if __name__ == "__main__":
    if not __debug__ or sys.version_info[0:2] != (3,12):
        raise SystemExit("Run Python 3.12 with assertions enabled")
    output = evidence().encode()
    wanted = HERE / "proof.json"
    if sys.argv[1:] == ["--write"]:
        wanted.write_bytes(output)
    assert wanted.read_bytes() == output
    files = ["../Scope.md", "Scope.md", "check.py", "proof.json", "Review.md"]
    receipt = "".join(sha256((HERE/n).read_bytes()).hexdigest()+"  "+n+"\n" for n in files)
    if sys.argv[1:] == ["--write"]:
        (HERE/"SHA256SUMS").write_bytes(receipt.encode())
    assert (HERE/"SHA256SUMS").read_bytes() == receipt.encode()
    print("Verified 7,000 fee residue classes, four minima and 24 synthetic branches.")
