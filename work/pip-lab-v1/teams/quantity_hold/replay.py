"""PIP-215. Base-sized orders against historical opening prices. No external I/O."""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal as D, InvalidOperation, ROUND_CEILING, ROUND_FLOOR, getcontext
import io
import json
from math import isfinite, sqrt
from statistics import fmean

from record import SNAP, TICKERS, check, read

getcontext().prec = 50
H = 3600
FEE = D(".001")
CEILING, LIMIT, FLOOR = D(".82"), D(".62"), D(".42")
ZERO, ONE, START, STOP = D(0), D(1), D(8), D(".85")
HEADER = "epoch,open,high,low,close,volume,turnover".split(",")
EPS = D("1e-42")


def epoch(d):
    return int(datetime.fromisoformat(d).replace(tzinfo=UTC).timestamp())


def iso(t):
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%MZ")


def month(t):
    return iso(t)[:7]


ARCHIVE = epoch("2025-07-25"), epoch("2026-12-28")
WINDOWS = {k:(epoch(a),epoch(b)) for k,a,b in (
    ("first", "2025-08-01", "2026-02-01"),
    ("second", "2026-02-01", "2026-08-01"),
    ("third", "2026-08-01", "2026-12-01"),
    ("prior", "2025-08-01", "2026-12-01"),
    ("december", "2026-12-01", "2026-12-28"),
    ("all", "2025-08-01", "2026-12-28"),
)}


@dataclass(frozen=True, slots=True)
class Rule:
    minimum: D
    maximum: D
    step: D
    tick: D
    quote_min: D
    quote_max: D
    min_funds: D
    quote_step: D


def read_rules():
    a = json.loads(read(SNAP/"kucoin_rules.json"))
    b = json.loads(read(SNAP/"kucoin_quotes.json"))
    check(a["status"] == b["status"] == 200, "Absent rules snapshot")
    x = {row["symbol"]:row for row in a["items"]}
    y = {row["symbol"]:row for row in b["items"]}
    check(len(a["items"]) == len(b["items"]) == len(TICKERS) and
          set(x) == set(y) == {s+"-USDT" for s in TICKERS}, "Unexpected markets")
    out = {}
    for name in TICKERS:
        k = name+"-USDT"
        r, f = x[k], y[k]
        check(r["baseCurrency"] == name and r["enableTrading"] is True and
              r["quoteCurrency"] == r["feeCurrency"] == "USDT", "Instrument " + k)
        check(D(r["takerFeeCoefficient"]) == D(f["takerCoefficient"]) == ONE and
              D(f["takerFeeRate"]) == FEE, "Rate " + k)
        fields = "baseMinSize baseMaxSize baseIncrement priceIncrement quoteMinSize quoteMaxSize minFunds quoteIncrement"
        vals = [D(r[key]) for key in fields.split()]
        check(all(v.is_finite() and v > 0 for v in vals), "Rules " + k)
        rule = Rule(*vals)
        check(rule.minimum <= rule.maximum and rule.quote_min <= rule.quote_max, "Limits")
        out[name] = rule
    return out


@dataclass(frozen=True, slots=True)
class Bar:
    o: D
    h: D
    l: D
    c: D


def parse(blob, left=ARCHIVE[0], right=ARCHIVE[1]):
    records = csv.reader(io.StringIO(blob.decode("ascii"), newline=""), strict=True)
    check(next(records, None) == HEADER, "Wrong CSV header")
    previous = left-H
    bars, invalid, seen, inconsistent = {}, {}, set(), []
    for r in records:
        check(len(r) == len(HEADER) and r[0].isdigit(), "Invalid timestamp or field count")
        t = int(r[0])
        check(t % H == 0 and left <= t < right and t > previous, "Timestamp range or order")
        seen.add(t)
        previous = t
        try:
            nums = [D(x) for x in r[1:]]
        except InvalidOperation:
            invalid[t] = "nonnumeric"
            continue
        if any(not v.is_finite() or v <= 0 or not isfinite(float(v)) or float(v) <= 0 for v in nums):
            invalid[t] = "inactive_or_nonfinite"
            continue
        o,h,l,c,v,q = nums
        if not l <= min(o,c) <= max(o,c) <= h:
            invalid[t] = "ohlc_bounds"
            continue
        if not D(".999")*l*v <= q <= D("1.001")*h*v:
            inconsistent.append(t)
        bars[t] = Bar(o,h,l,c)
    missing = sorted(set(range(left,right,H))-seen)
    return bars, dict(rows=len(seen), valid=len(bars), missing=missing,
                      invalid=invalid, turnover_price_warnings=inconsistent)


def features(closes):
    last = closes[-1]
    r6,r24 = last/closes[-7]-1, last/closes[-25]-1
    moves = [closes[i]-closes[i-1] for i in range(-14,0)]
    total = sum(abs(t) for t in moves)
    rsi = sum(max(t,0) for t in moves)/total if total else .5
    ma = fmean(closes[-24:])
    sig = sqrt(fmean((x-ma)**2 for x in closes[-24:]))
    return r6, r24, rsi, ((last-ma)/sig if sig > 0 else 0.)


def history(book, d):
    rows = {}
    for s in TICKERS:
        try:
            closes = [float(book[s][t].c) for t in range(d-168*H,d,H)]
        except KeyError:
            return None
        rows[s] = features(closes)
    return rows


def rank(rows, exclude=None):
    if rows is None:
        return None, "missing", None
    chosen = {s:v for s,v in rows.items() if s != exclude}
    rising = sum(v[1] > 0 for v in chosen.values())
    breadth = rising/len(chosen)
    if breadth >= .6:
        picks = [(-r24,s) for s,(r6,r24,_,_) in chosen.items() if min(r6,r24) > 0]
        regime = "up"
    elif breadth <= .4:
        picks = [(z,s) for s,(_,_,rsi,z) in chosen.items() if z < -1.75 and rsi < .4]
        regime = "down"
    else:
        picks = []
        regime = "neutral"
    return (min(picks)[1] if picks else None), regime, rising


def terms(cash):
    return min(LIMIT, CEILING, cash/10)


def ticked(ref, rule, bp, buy):
    factor = ONE+(D(bp) if buy else -D(bp))/10_000
    rounding = ROUND_CEILING if buy else ROUND_FLOOR
    return (ref*factor/rule.tick).to_integral_value(rounding=rounding)*rule.tick


def bounds(rule, price, units, fractional):
    if price <= 0:
        return "zero_price"
    if fractional:
        return None
    if units < rule.minimum:
        return "base_min"
    if units > rule.maximum:
        return "base_max"
    if units % rule.step:
        return "base_step"
    gross = units*price
    if gross < rule.min_funds:
        return "min_funds"
    if gross < rule.quote_min:
        return "quote_min"
    if gross > rule.quote_max:
        return "quote_max"
    return None


@dataclass(frozen=True, slots=True)
class Ticket:
    cap: D
    price: D
    units: D
    principal: D
    debit: D
    stress: D
    refused: str | None


def size(cash, ref, rule, bp, fractional=False):
    cap = terms(cash)
    price = ticked(ref,rule,bp,True)
    check(price > 0 and cap >= 0, "Invalid purchase reference")
    if fractional:
        principal = cap/(ONE+FEE)
        q = principal/price
        debit = cap
    else:
        lots = (cap/(price*rule.step*(ONE+FEE))).to_integral_value(rounding=ROUND_FLOOR)
        q = lots*rule.step
        principal = q*price
        debit = principal*(ONE+FEE)
        check(debit <= cap < (q+rule.step)*price*(ONE+FEE), "Sizing step")
    stress = ticked(price*STOP, rule, bp, False)
    why = bounds(rule,price,q,fractional)
    stress_why = bounds(rule,stress,q,fractional)
    if cap < FLOOR*(ONE+FEE):
        why = "cash_floor"
    elif not why and principal < FLOOR:
        why = "lot_floor"
    elif not why and stress_why:
        why = "stress_" + stress_why
    return Ticket(cap,price,q,principal,debit,stress,why)


@dataclass(slots=True)
class Decline:
    high: D = START
    dd: D = ZERO
    high_t: int | None = None
    first: int | None = None
    last: int | None = None

    def add(self, value, t):
        if value > self.high:
            self.high, self.high_t = value,t
        if self.high-value > self.dd:
            self.dd, self.first, self.last = self.high-value,self.high_t,t


def sale(book, s, e, planned, ticket, rule, bp, fractional, passive, free, marks):
    q = ticket.units
    threshold = ticket.price*STOP
    missing_marks = 0
    for t in range(e,planned+H,H):
        bar = book[s].get(t)
        if bar is None:
            return t, "missing_exit" if t == planned else "missing_hold", None, None, missing_marks
        if t == planned:
            why, ref = "time", bar.o
        elif not passive and bar.l <= threshold:
            why, ref = "stop", min(threshold,bar.o)
        else:
            px = ticked(bar.c,rule,bp,False)
            if bounds(rule,px,q,fractional):
                missing_marks += 1
            else:
                marks.add(free+q*px*(ONE-FEE), t)
            continue
        px = ticked(ref,rule,bp,False)
        blocked = bounds(rule,px,q,fractional)
        if blocked:
            return t, "sale_"+blocked, ref, None, missing_marks
        return t, why, ref, px, missing_marks
    raise AssertionError("Missing planned exit")


def run(book, signal, rules, left, right, bp, kind, *, original=None, events=False):
    """Fixed lists retest funding at both gates with no new nominations."""
    passive, frac = kind == "sol", kind == "frac"
    cash, closed_net = START, ZERO
    settled, marked = Decline(), Decline()
    totals = Counter({k:0 for k in ("reviews", "signals", "missed_history", "busy", "late",
                    "rejected_close", "rejected_open", "missed_entry", "missing_marks", "wins", "stops")})
    money = Counter({k:ZERO for k in ("debit", "credit", "fees", "gross", "adverse_and_ticks",
                                     "unused_cap", "principal")})
    failures, reasons = Counter(), Counter()
    busy = left-H
    trades, review_log, effects = [], [], []
    unresolved, pending = None, None
    times = [left] if passive else (sorted(original) if original is not None else range(left,right,6*H))

    for d in times:
        totals["reviews"] += 1
        if passive:
            s,reg = "SOL","passive"
        elif original is not None:
            s,reg = original[d],"fixed"
        else:
            s,reg,_ = signal[d]
        def log(tag, stage=None, ticket=None):
            if events:
                review_log.append([d,s,reg,tag,stage,
                    ticket.cap if ticket else None, ticket.price if ticket else None,
                    ticket.units if ticket else None, ticket.principal if ticket else None])
        if reg == "missing" or (passive and d-H not in book[s]):
            totals["missed_history"] += 1
            log("missing_history")
            if passive:
                unresolved,pending = d-H,dict(reason="passive_missing_history",debit=ZERO)
                break
            continue
        if not s:
            log("abstain")
            continue
        totals["signals"] += 1
        if d <= busy:
            totals["busy"] += 1
            log("busy")
            continue
        if not passive and d+25*H >= right:
            totals["late"] += 1
            log("late")
            continue
        e = d+H
        rule = rules[s]
        holdings = None
        for stage, stamp in (("close",d-H),("open",e)):
            bar = book[s].get(stamp)
            if bar is None:
                check(stage == "open", "Missing gate history")
                totals["missed_entry"] += 1
                log("missing_entry",stage)
                if passive:
                    unresolved,pending = stamp,dict(reason="passive_missing_entry",debit=ZERO)
                break
            ref = bar.c if stage == "close" else bar.o
            test = size(cash, ref, rule, bp, frac)
            if test.refused:
                totals["rejected_"+stage] += 1
                failures[(stage,s,test.refused)] += 1
                reasons[test.refused] += 1
                log(test.refused,stage,test)
                if passive:
                    unresolved,pending = stamp,dict(reason="passive_"+test.refused,debit=ZERO)
                break
            if stage == "open":
                holdings = test
        if unresolved is not None:
            break
        if holdings is None:
            continue
        u = holdings
        check(u.debit <= terms(cash) and u.principal >= FLOOR and u.units > 0, "Budget")
        free = cash-u.debit
        planned = right-H if passive else e+24*H
        t, why, raw_sale, px, absent = sale(book,s,e,planned,u,rule,bp,frac,passive,free,marked)
        totals["missing_marks"] += absent
        if px is None:
            unresolved = t
            pending = dict(reason=why, decision=d, symbol=s, entry=e, units=u.units,
                           debit=u.debit, retained_cash=free)
            log(why,"hold",u)
            break
        credit = u.units*px*(ONE-FEE)
        net = credit-u.debit
        cash = free+credit
        closed_net += net
        check(abs(START+closed_net-cash) < EPS, "Settlement")
        settled.add(cash,t)
        marked.add(cash,t)
        trades.append([d,s,e,t,why,u.units,u.price,px,u.debit,credit,net,cash])
        fees = (u.principal+u.units*px)*FEE
        gross = (raw_sale-ref)*u.units
        adverse = ((u.price-ref)+(raw_sale-px))*u.units
        check(abs(gross-adverse-fees-net) < EPS and adverse >= 0, "Cost attribution")
        effects.append([ref,raw_sale,u.cap,u.principal,u.cap-u.debit,fees,adverse,gross,u.stress])
        money.update(dict(debit=u.debit,credit=credit,fees=fees,adverse_and_ticks=adverse,
                          gross=gross,unused_cap=u.cap-u.debit,principal=u.principal))
        totals["wins"] += int(net > 0)
        totals["stops"] += int(why == "stop")
        log("sale",why,u)
        busy = t

    check(abs(money["credit"]-money["debit"]-closed_net) < EPS, "Closed cash")
    check(abs(money["gross"]-money["adverse_and_ticks"]-money["fees"]-closed_net) < EPS,
          "Closed costs")
    check(totals["reviews"] >= totals["signals"] + totals["missed_history"], "Review count")
    if unresolved is None:
        check(totals["signals"] == len(trades)+sum(totals[k] for k in (
            "busy","late","rejected_close","rejected_open","missed_entry")), "Signal count")
    result = dict(totals)
    result.update(cash=cash if unresolved is None else None,
                  net=closed_net if unresolved is None else None,
                  closed_net=closed_net, settled_dd=settled.dd, marked_dd=marked.dd,
                  unresolved=unresolved, pending=pending, sales=trades,
                  money=dict(money), reasons=dict(reasons),
                  refusals=[[k[0],k[1],k[2],n] for k,n in sorted(failures.items())],
                  peak=settled.high, peak_when=settled.high_t,
                  settled_decline=[settled.first,settled.last],
                  marked_decline=[marked.first,marked.last],
                  transfer_room=max(ZERO,closed_net) if unresolved is None else None)
    return result,review_log,effects


def best(trades):
    by_asset = defaultdict(lambda:ZERO)
    for row in trades:
        by_asset[row[1]] += row[10]
    top = min(((-t[10],t[0]) for t in trades if t[10] > 0),default=(0,None))[1]
    name = min(((-v,k) for k,v in by_asset.items() if v > 0),default=(0,None))[1]
    return top,name,dict(sorted(by_asset.items()))


def challenge(result, book, signals, rules, left, right, bp, kind):
    trades = result["sales"]
    top, name, amounts = best(trades)
    result.update(best_d=None,best_asset=None,no_best=None,rerank=None,by_asset=amounts)
    if result["unresolved"] is not None:
        return
    result.update(best_d=top,best_asset=name)
    if top is not None:
        fixed = {t[0]:t[1] for t in trades if t[0] != top}
        omitted,_,_ = run(book,signals[None],rules,left,right,bp,kind,original=fixed)
        result["no_best"] = omitted["cash"]
        result["no_best_sales"] = len(omitted["sales"])
        result["no_best_blocks"] = omitted["rejected_close"]+omitted["rejected_open"]
        result["no_best_unresolved"] = omitted["unresolved"]
    if name is not None:
        result["rerank"],_,_ = run(book,signals[name],rules,left,right,bp,kind)
