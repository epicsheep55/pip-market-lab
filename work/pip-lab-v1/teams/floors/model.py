"""PIP-32 synthetic balance sheets. No price fetching, wallet access or execution."""
from dataclasses import dataclass
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "core"))
from ledger import DOLLAR as U, PRICE as P, MINIMUM, Settings, offer, ceildiv, require

PLAN = "cb2ba173e21d4b7594db66f9aab744842f13151dd0925fba2869ad5401870b9d"
ORDER_HASH = "9770e9cdeaca027768fced29da6be13ff7a82c08421204e9d4d58e099c30c6ea"
STARTS = (100, 1_000)
SHARES = (100, 90, 80)
SHOCKS = (20, 0, -30, -50)
PATHS = {"flat": (0,)*8, "gain": (10,)*8,
         "early": (-35,)+(25,)*7, "late": (25,)*7+(-35,)}
COSTS = {"base": Settings(), "stress": Settings(bps=50,fixed=50_000)}
GATES = ("original", "relaxed")
MODES = ("no_draw", "repeat")
PRICE = 100 * P


def growth(h):
    require(h >= 100*U, "unsupported illustrative high")
    return 50*U + (h-100*U)//18


def floor(h, share):
    return ceildiv((h-growth(h))*share, 100)


def cap(balance, budget, gate):
    return min(820_000, balance//10, budget) if gate == "original" else budget


def admission(budget, cost):
    return offer("illustration", 0, PRICE, budget, cost)


def min_entry(cost, gross_min=MINIMUM):
    q = max(gross_min, ceildiv(MINIMUM*100,85))
    return q + cost.fee(q)


def first_profit_ticket(cost, need):
    """At $100 each 1e-8 quantity tick costs exactly one microdollar.

    With +10% gross, optimistic profit before adverse integer rounding is
    q*(10000-21*bps)/100000 - 2*fixed. Scan forward to avoid assuming that
    fee rounding makes the result monotone at single-microdollar resolution.
    """
    start = ceildiv((need+2*cost.fixed)*100_000, 10_000-21*cost.bps)
    for q in range(start, start+200):
        debit = q + cost.fee(q)
        gross = 11*q//10
        pnl = gross - cost.fee(gross) - debit
        if pnl >= need:
            lot = admission(debit, cost)
            require(lot is not None and lot.mark(110*P, cost)-lot.debit == pnl,
                    "profit boundary does not reconcile")
            return debit
    raise ValueError("profit boundary not found")


def boundary(h, cost):
    core = h-growth(h)
    minimum = min_entry(cost)
    needed = {"entry":minimum, "half_gap":min_entry(cost, 10*U),
              "fresh_min":first_profit_ticket(cost,2*minimum),
              "fresh_full":first_profit_ticket(cost,16*U)}
    rows = []
    for reason, debit in needed.items():
        rows.append(dict(test=reason, high=h, core=core, minimum_budget=debit,
                         maximum_initial_floor=core-debit if debit <= core else None,
                         shortfall_even_at_zero_floor=max(0,debit-core),
                         minimum_seed=minimum, free_needed=2*minimum))
    return rows


@dataclass
class Epoch:
    peak: int = 0
    income: int = 0
    last_failure: int = -1000
    net_at_failure: int = 0
    peak_at_failure: int = 0
    lock_at_failure: int = 0

    def settle(self, net, failed, day, locked):
        self.income += net
        self.peak = max(self.peak, self.income)
        if failed:
            # Include the concurrent sale in the failure baseline, positive
            # or negative. No coincident win becomes a fresh gain.
            self.last_failure = day
            self.net_at_failure = self.income
            self.peak_at_failure = self.peak
            self.lock_at_failure = locked

    def capacity(self, cash, locked, basis):
        new_lock = locked-self.lock_at_failure
        require(new_lock >= 0, "locked floor reversed")
        return max(0, min(cash-locked-basis, self.income-self.net_at_failure-new_lock,
                          self.income-self.peak_at_failure-new_lock))


@dataclass
class Case:
    dollars: int
    share: int
    shock: int
    path: str
    cost: str
    mode: str
    gate: str

    @property
    def key(self):
        return "/".join(map(str, (self.dollars, self.share, self.shock, self.path,
                                  self.cost, self.mode, self.gate)))


def run(case, omit=None):
    require(case.share in SHARES and case.gate in GATES and case.mode in MODES,
            "invalid experiment")
    start = h = equity = case.dollars*U
    stake = initial_stake = growth(h)
    locked = first_lock = floor(h, case.share)
    basis = start-stake-locked
    cost = COSTS[case.cost]
    epoch = Epoch()
    path = (case.shock,) + PATHS[case.path]
    trace = []
    losses = paid = completed = denied = new_stakes = 0
    peak_credit = max_gap = 0
    min_cash_over_floor = basis
    status = "complete"
    for t, change in enumerate(path):
        day = t*28
        before = equity
        old_lock = locked
        budget = cap(before, min(basis,before-locked-stake), case.gate)
        require(budget >= 0, "attempt to touch locked cash")
        lot = admission(budget, cost) if t != omit else None
        debit = lot.debit if lot else 0
        purchase_fee = lot.fee if lot else 0
        gross = lot.gross((100+change)*P) if lot else None
        blocked = lot is not None and gross < MINIMUM
        ending_fee = cost.fee(gross) if lot and not blocked else 0
        proceeds = gross-ending_fee if lot and not blocked else None
        mark = lot.mark((100+change)*P,cost) if blocked else 0
        net = proceeds-debit if proceeds is not None else 0
        paid += purchase_fee+ending_fee
        denied += int(lot is None and basis > 0 and t != omit)
        completed += int(proceeds is not None)
        cash_during = before - stake - debit
        require(cash_during >= locked, "floor used during purchase")
        # Entire Growth impairment is an all-in cost. Only the market balance
        # can settle. A refused sale creates a mark and no settled income.
        losses += stake
        cash = cash_during + (proceeds if proceeds is not None else 0)
        equity = cash+mark
        if not blocked:
            h = max(h, equity)
            locked = floor(h, case.share)
        require(locked >= old_lock and cash >= locked, "nominal floor breach")
        min_cash_over_floor = min(min_cash_over_floor,cash_during-old_lock,cash-locked)
        max_gap = max(max_gap, h-equity)
        frozen = 10*equity <= 7*h
        epoch.settle(net, stake>0, day, locked)
        fresh = epoch.capacity(cash,locked,basis) if not blocked else 0
        peak_credit = max(peak_credit,fresh)
        elapsed = day-epoch.last_failure
        candidate = min(8*U, fresh//2)
        test = admission(cap(cash,candidate,case.gate), cost)
        if blocked:
            gate = "sale_unresolved"
        elif frozen:
            gate = "permanent_halt"
        elif elapsed < 28:
            gate = "wait"
        elif not fresh:
            gate = "no_new_profit"
        elif case.gate == "original":
            gate = "original_cap"
        elif test is None:
            gate = "too_small"
        else:
            gate = "fundable"
        # This counterfactual simulates timing only. No actual proof was supplied.
        seed = candidate if gate == "fundable" and case.mode == "repeat" and t < 8 else 0
        if seed:
            new_stakes += 1
            require(seed <= cash-locked-basis and 2*seed <= fresh and elapsed >= 28
                    and not stake, "ineligible seed")
        require(start + epoch.income - losses - (debit if blocked else 0) == cash,
                "cash did not reconcile")
        trace.append(dict(step=t, day=day, change_pct=change, before=before,
                          growth_lost=stake, market_budget=budget, debit=debit,
                          units_e8=lot.units if lot else 0, buy_fee=purchase_fee, gross=gross,
                          sell_fee=ending_fee, proceeds=proceeds, realized_change=net,
                          cumulative_income=epoch.income, income_peak=epoch.peak,
                          last_failure_day=epoch.last_failure, failure_income=epoch.net_at_failure,
                          failure_peak=epoch.peak_at_failure, increased_lock=locked-old_lock,
                          high=h, locked=locked, cash_before_seed=cash, unpaid_mark=mark,
                          unused_core_above_basis=max(0,cash-locked-basis-seed),
                          fresh_before_seed=fresh, gate=gate, funding_ceiling=candidate,
                          conditional_seed=seed, remaining_core_cash=cash-seed,
                          permanent_halt=frozen))
        stake = seed
        if blocked or frozen:
            status = "sale_unresolved" if blocked else "permanent_halt"
            break
    require(stake == 0, "untested pending commitment")
    return dict(case=case.key, milestone=start, floor_pct=case.share, shock_pct=case.shock,
                path=case.path, costs=case.cost, mode=case.mode, order_cap=case.gate,
                initial_growth=initial_stake, initial_floor=first_lock,
                risk_basis=basis, ending_floor=locked, ending_cash=cash,
                unsettled_mark=mark, total_mark=equity, peak=h, largest_drop=max_gap,
                extra_growth_lost=losses-initial_stake, peak_credit=peak_credit,
                final_credit=fresh, final_gate=gate, conditional_seeds=new_stakes,
                actual_approved=0, market_sales=completed, blocked_buys=denied,
                market_fees=paid, realized_market_net=epoch.income, status=status,
                min_cash_above_floor=min_cash_over_floor, frozen=frozen), trace

