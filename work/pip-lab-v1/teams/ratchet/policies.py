"""PIP-24. Sealed cash never covers a debit, charge, shortfall or refused sale."""
from dataclasses import dataclass
import hashlib
import json
from math import isqrt
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
CORE = ROOT.parent / "core"
sys.path.insert(0, str(CORE))
from ledger import DOLLAR as U, MINIMUM, PRICE, Settings, offer, require

PLAN = "9410b7c83f827432a983cc332353dc848f3bd7f20cfbfc6a3eb0081418aa7be5"
TAPE = "1f513a4d20e14d3e276a0007d1f9e89758130b8745e7945be0c615d46d4edc25"
ORDERS = "9770e9cdeaca027768fced29da6be13ff7a82c08421204e9d4d58e099c30c6ea"
RULES = ("no_split", "immediate", "delayed", "marginal20", "example_fit")
MODES = ("allocation", "minimums", "settlement_halt", "existing_cap")
COSTS = dict(zero=Settings(bps=0), base=Settings(), high=Settings(bps=50),
             fixed=Settings(fixed=50_000))
STARTS = (8, 16, 100, 1_000)
LEVELS = (8, 12, 16, 32, 64, 100, 1_000, 10_000, 100_000)
CROSSINGS = (8, 16, 12, 16, 20, 16, 20, 24)
ARTIFICIAL = dict(step_down=(-10,)*5, gap=(-50,),
                  crossing=(100,-50,100,25,-50,100,25),
                  gains_first=(100,50,50,-50,-40,-30),
                  losses_first=(-30,-40,-50,50,50,100))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def limit(rule, h):
    require(h >= 8*U, "invalid high")
    if rule == "no_split":
        return h
    if rule == "immediate":
        return min(h, isqrt(8*U*h))
    if rule == "delayed":
        return min(h, isqrt(16*U*h))
    if rule == "marginal20":
        return h if h <= 16*U else 16*U + (h-16*U)//5
    if rule == "example_fit":
        if h <= 16*U:
            return h
        if h <= 100*U:
            return 16*U + (h-16*U)*17//42
        return 50*U + (h-100*U)//18
    raise ValueError(rule)


def ceiling(balance, usable):
    return min(balance//10, 820_000, usable)


@dataclass(frozen=True)
class Pair:
    entry: int
    exit: int
    name: str
    start: str
    finish: str


def paths():
    for p, expected in ((ROOT/"Protocol.md", PLAN), (CORE/"trace.json", TAPE),
                        (CORE/"ledger.py", ORDERS)):
        require(digest(p) == expected, "frozen input changed")
    source = json.loads((CORE/"trace.json").read_bytes())["events"]["8/unsplit"]
    require(len(source) == 164, "wrong trace")
    observed = []
    for enter, leave in zip(source[::2], source[1::2]):
        require(enter["event"] == "buy" and leave["event"] == "sale" and
                enter["name"] == leave["name"] and enter["time"] < leave["time"] and
                (not observed or enter["time"] > observed[-1].finish), "pair mismatch")
        observed.append(Pair(enter["px"], leave["px"], enter["name"],
                             enter["time"], leave["time"]))
    out = dict(full=observed, first41=observed[:41], last41=observed[41:])
    for name, returns in ARTIFICIAL.items():
        out[name] = [Pair(100*PRICE, (100+x)*PRICE, "artificial", str(i), str(i))
                     for i,x in enumerate(returns, 1)]
    return out


class Account:
    def __init__(self, rule, high):
        self.rule, self.h, self.start = rule, high, high
        self.equity = high
        self.locked = self.original_lock = high - limit(rule, high)
        self.paid_over = self.transfers = self.quarantine = 0
        self.drawdown = 0.0

    def ready(self):
        return min(self.equity - self.locked - self.quarantine, limit(self.rule, self.h))

    def settle(self, total):
        require(total >= self.locked and not self.quarantine, "protection breached")
        prior, old_cash = self.locked, self.equity
        self.equity = total
        self.h = max(self.h, total)
        self.locked = self.h - limit(self.rule, self.h)
        delta = self.locked - prior
        require(0 <= delta <= max(0, total-old_cash), "reversed or excessive sweep")
        self.paid_over += delta
        self.transfers += int(delta > 0)
        self.drawdown = max(self.drawdown, 1-total/self.h)
        require(self.ready() + self.locked == self.equity, "cash outside sleeves")
        require(self.original_lock + self.paid_over == self.locked, "reserve mismatch")
        return delta

    def halt(self):
        if 10*self.equity <= 7*self.h:
            cause = "account_halt"
        elif 4*self.ready() <= 3*limit(self.rule, self.h):
            cause = "growth_halt"
        else:
            return None
        self.quarantine = self.ready()
        return cause


def continuous(budget, pair, cost):
    numerator = (budget-cost.fixed) * pair.exit * (10_000-cost.bps)
    denominator = pair.entry * (10_000+cost.bps)
    require(budget > cost.fixed and numerator >= cost.fixed*denominator,
            "fixed fees unaffordable, no draw from Core")
    return numerator//denominator - cost.fixed


def replay(rule, start, tape, cost_name, mode, trail=None):
    require(mode in MODES, "unknown mode")
    s = COSTS[cost_name]
    b = Account(rule, start)
    denied = sales = fees = open_mark = pending_cash = realized = 0
    state = "complete"
    blocked_gross = None
    net_mark = start
    last = 0
    for step, pair in enumerate(tape, 1):
        last = step
        g = b.ready()
        budget = ceiling(b.equity, g) if mode == "existing_cap" else g
        before = b.equity
        event = dict(step=step, budget=budget, equity_before=before)
        if mode == "allocation":
            debit, proceeds = budget, continuous(budget, pair, s)
        else:
            lot = offer(pair.name, step, pair.entry, budget, s)
            if not lot:
                denied += 1
                state = "cap_denied" if mode == "existing_cap" else "too_small"
                if trail is not None:
                    trail.append(dict(**event, action=state, settled=before, locked=b.locked))
                continue
            fees += lot.fee
            debit = lot.debit
            gross = lot.gross(pair.exit)
            if gross < MINIMUM:
                state = "unresolved_sale"
                open_mark = lot.mark(pair.exit, s)
                blocked_gross = gross
                pending_cash = before-debit-b.locked
                require(pending_cash >= 0, "sale fallback touched Core")
                net_mark = b.locked + pending_cash + open_mark
                if trail is not None:
                    trail.append(dict(**event, action=state, locked=b.locked, debit=debit,
                                      gross=gross, indicative_net=open_mark, cash=before-debit))
                break
            proceeds = lot.mark(pair.exit, s)
            fees += s.fee(gross)
        require(debit <= g, "borrowed principal")
        realized += proceeds-debit
        sales += 1
        net_mark = before - debit + proceeds
        delta = b.settle(net_mark)
        state = "complete"
        halt = b.halt() if mode in ("settlement_halt", "existing_cap") else None
        if trail is not None:
            trail.append(dict(**event, action=halt or "settled", debit=debit, proceeds=proceeds,
                              settled=b.equity, high=b.h, locked=b.locked, sweep=delta,
                              quarantine=b.quarantine, available=b.ready()))
        if halt:
            state = halt
            break
    require(start + realized == b.equity, "net gain mismatch")
    unresolved = state == "unresolved_sale"
    cash = b.locked + pending_cash if unresolved else b.equity
    unassigned = cash-b.locked-b.quarantine-(pending_cash if unresolved else b.ready())
    require(unassigned == 0 and cash+open_mark == net_mark, "unassigned or unpriced funds")
    return dict(policy=rule, start=start, cost=cost_name, mode=mode,
                opportunities=len(tape), observed=last, completed=sales, denied=denied,
                status=state, last_settled=b.equity, end_mark=net_mark, cash=cash,
                available_growth=0 if unresolved else b.ready(), pending_cash=pending_cash,
                outstanding_mark=open_mark, blocked_gross=blocked_gross,
                final_high=b.h, growth_ceiling=limit(rule, b.h), locked=b.locked,
                quarantined=b.quarantine, spare_core=unassigned, swept=b.paid_over,
                sweep_count=b.transfers, max_settled_decline_pct=round(100*b.drawdown, 6),
                model_cost_debits=None if mode == "allocation" else fees)

