"""Causal execution model for the saved PIP-220 history."""
from collections import namedtuple
from dataclasses import dataclass
from decimal import ROUND_FLOOR
from source import (
    Z,H,ZERO,STARTING,RATE,STOP,CENT,CHARGE,START,END,COINS,Allowance,need,
    order,mon,display,ticked,offer,legal,
)


@dataclass(frozen=True)
class Scenario:
    slots: int
    bp: int
    rule: str

    def __post_init__(self):
        need(self.slots in (1,3) and self.bp in (10,40) and self.rule in ("patient","immediate"), "case")

    def labels(self):
        return {"slots":self.slots,"bp":self.bp,"rule":self.rule}


@dataclass
class Open:
    D: int
    s: str
    E: int
    buy: Z
    raw_buy: Z
    qty: Z
    left: Z
    due: int | None = None
    reason: str = ""

    def basis(self):
        return self.left*self.buy*(1+CHARGE)

    def trigger(self, t, last_low):
        need(t >= self.E, "time")
        if self.due is not None or t == self.E:
            return
        if last_low <= self.buy*STOP:
            self.reason = "stop"
        elif t == self.E + 24*H:
            self.reason = "time"
        elif t > self.E + 24*H:
            raise ValueError("skipped time exit")
        else:
            return
        self.due = t


Point = namedtuple("Point","hour cash settled mark positions queued basis queued_basis")
Fill = namedtuple("Fill","D E symbol t reason due raw_buy buy initial qty raw_exit sell credit net left "
                           "limit move fees adverse tick drag")
Purchase = namedtuple("Purchase","D E symbol qty budget raw buy debit limit")
Scan = namedtuple("Scan","D symbol state budget slots original_cash")
Balance = namedtuple("Balance","t D symbol qty due cost raw_close mark")
Reference = namedtuple("Reference","reason qty px value left attempts fills debit")


def funds(bank, inventory):
    return bank + sum((p.basis() for p in inventory.values()),ZERO)


def budget(bank, inventory):
    return (funds(bank,inventory)*RATE).quantize(CENT,rounding=ROUND_FLOOR)


def decide(t, name, cash, positions, slots, bars, rules, bp):
    lim = budget(cash,positions)
    if len(positions) >= slots:
        return lim,"full"
    if lim <= 0 or lim > cash:
        return lim,"cash"
    if t+25*H >= END:
        return lim,"late"
    if name is None:
        return lim,"no_signal"
    if name in positions:
        return lim,"held"
    prior = bars[name][t-H]
    quote = order(rules[name],prior.c,prior.trade,lim,bp)
    return lim,"close_"+quote.reject if quote.reject else "ready"


def close_piece(case,p,t,r,raw,allowance):
    need(p.due is not None and t>=p.due and t>p.E, "early sale")
    px = ticked(r,raw,case.bp)
    cap = allowance.left[p.s]
    qty = offer(r,px,p.left,cap if case.rule=="patient" else None)
    gross = qty*px
    if case.rule == "patient":
        allowance.spend(p.s,gross)
    before = p.basis()
    p.left -= qty
    credit = gross*(1-CHARGE)
    change = credit-qty*p.buy*(1+CHARGE)
    need(change==credit+p.basis()-before,"slice debit")
    move = (raw-p.raw_buy)*qty
    fees = qty*(p.buy+px)*CHARGE
    adverse = qty*(p.raw_buy+raw)*case.bp/10000
    tick = move-adverse-fees-change
    drag = fees+adverse+tick
    need(tick >= 0 and move-drag == change, "cost reconciliation")
    return Fill(p.D,p.E,p.s,t,p.reason,p.due,p.raw_buy,p.buy,p.qty,qty,raw,px,
                credit,change,p.left,cap,move,fees,adverse,tick,drag)


def mark(left, r, raw, bp):
    p = ticked(r,raw,bp)
    return p*left*(1-CHARGE) if legal(r,p,left) else None


@dataclass
class Replay:
    case: Scenario
    buys: list[Purchase]
    fills: list[Fill]
    scans: list[Scan]
    points: dict[int,Point]
    held: list[Balance]


def play(case,bars,rules,signals,end=END,subset=None,start=START,detail=True):
    """Steps remain in time order for mixed pending, intramonth and partial positions."""
    cash = STARTING
    positions = {}
    held = []
    pending = None
    scans,buys,attempts = [],[],[]
    points = {start-H:Point(start-H,cash,cash,cash,0,0,ZERO,ZERO)}
    running = ZERO
    for t in range(start,end,H):
        last = {s:bars[s][t-H] for s in COINS}
        capacity = Allowance(last)
        if (t-start)%(6*H)==0 and (subset is None or t in subset):
            need(pending is None, "multiple pending")
            s = signals[t] if subset is None else subset[t]
            lim,state = decide(t,s,cash,positions,case.slots,bars,rules,case.bp)
            scans.append(Scan(t,s,state,lim,len(positions),cash))
            if state == "ready":
                pending = scans[-1]
        if pending is not None and pending.D + H == t:
            s = pending.symbol
            need(s not in positions and len(positions)<case.slots, "duplicate name or slot")
            lim = min(pending.budget,budget(cash,positions))
            if not 0 < lim <= cash:
                state="cash_open"
            else:
                # No low, close, high or turnover of this hour is used for a trade here.
                raw = bars[s][t].o
                gate=order(rules[s],raw,last[s].trade,lim,case.bp)
                if gate.reject:
                    state="open_"+gate.reject
                else:
                    state="accepted"
                    capacity.spend(s,gate.gross)
                    positions[s] = Open(pending.D,s,t,gate.price,raw,gate.units,gate.units)
                    need(positions[s].basis() == gate.debit,"debit")
                    cash -= gate.debit
                    need(cash>=0,"borrowing")
                    buys.append(Purchase(pending.D,t,s,gate.units,lim,raw,gate.price,gate.debit,last[s].trade/100))
            scans[-1] = pending._replace(state=state)
            pending = None

        for s,p in list(positions.items()):
            p.trigger(t,last[s].l)
            if p.due is None:
                continue
            f = close_piece(case,p,t,rules[s],bars[s][t].o,capacity)
            attempts.append(f)
            cash += f.credit
            running += f.net
            if p.left == 0:
                del positions[s]

        # These closing marks come strictly after this hour's last sale attempt.
        capital = funds(cash,positions)
        need(capital == STARTING+running,"cash and basis")
        queued = [p for p in positions.values() if p.due is not None]
        quote = cash
        for s,p in positions.items():
            est=mark(p.left,rules[s],bars[s][t].c,case.bp)
            quote=quote+est if quote is not None and est is not None else None
            if detail and (t+H==end or ((t+H)%(24*H)==0 and mon(t+H)!=mon(t))):
                held.append(Balance(t+H,p.D,s,p.left,p.due,p.basis(),bars[s][t].c,est))
        point=Point(t,cash,capital,quote,len(positions),len(queued),capital-cash,
                    sum((p.basis() for p in queued),ZERO))
        if detail or t+H==end:
            points[t]=point
    need(pending is None,"pending")
    need(len(buys)==len(positions)+sum(f.left==0 for f in attempts),"inventory count")
    need(len(buys)==sum(x.state=="accepted" for x in scans), "review states")
    need(STARTING+sum((x.credit for x in attempts),ZERO)-sum((b.debit for b in buys),ZERO)==cash,
         "cash ledger")
    return Replay(case,buys,attempts,scans,points,held)


def passive(case,bars,rules,end):
    s="SOL"
    b=bars[s]
    r=rules[s]
    cap=STARTING*RATE*case.slots
    d=order(r,b[START-H].c,b[START-H].trade,cap,case.bp)
    e=order(r,b[START+H].o,b[START].trade,cap,case.bp)
    if d.reject or e.reject:
        return Reference("blocked",ZERO,ZERO,ZERO,ZERO,0,0,ZERO),[]
    p=Open(START,s,START+H,e.price,b[START+H].o,e.units,e.units,end-24*H,"passive")
    net=ZERO
    parts=[]
    for t in range(end-24*H,end,H):
        capacity = Allowance({s:b[t-H]})
        item=close_piece(case,p,t,r,b[t].o,capacity)
        parts.append(item)
        net+=item.net
        if p.left==0:
            break
    return Reference("ok" if p.left==0 else "open",e.units,e.price,net,p.left,len(parts),
                     sum(x.qty>0 for x in parts),e.debit),parts
