"""Offline PIP-304 replication using discounted spending and divisible portfolio units."""
from decimal import Decimal as D, getcontext
from dataclasses import dataclass
from statistics import median
from math import prod
from collections import Counter

getcontext().prec = 44
ZERO, ONE, CENT = D(0), D(1), D(".01")
TARGET, START = D(4000), D(40000)
CHARGES = {"base":(D(".002"), D(".0005")), "stress":(D(".005"), D(".002"))}
WINDOWS = [(180,120),(120,60),(240,120)]
GROUPS = {"value":(4,4),"growth":(1,4),"weak":(4,1),"cheapGrowthWeak":(1,1),"mix":None}
INFLATION = [D("1.03")**(D(i)/12) for i in range(361)]

@dataclass(frozen=True)
class Ledger:
    saved: D
    paid: int
    end: D
    minimum: D
    full: bool
    kept: bool
    guarded: bool
    both: bool
    profit: D

def trial(saved, factors):
    # Redeem at prior unit value before updating it.
    units, price, low, paid, check = saved, ONE, saved, 0, saved
    for multiplier in factors:
        if units * price >= START + TARGET:
            units -= TARGET / price
            paid += 1
            check -= TARGET
        price *= multiplier
        check *= multiplier
        low = min(low, units * price)
        assert abs(check-units*price) < D("1e-21")
    end = units * price
    full = paid == len(factors)
    kept = full and end >= saved
    guarded = full and low >= START
    return Ledger(saved,paid,end,low,full,kept,guarded,kept and guarded,end+TARGET*paid-saved)

def straight(saved, factors, payout, retain=True):
    """Separate cash check for the bounds from Envelope.md."""
    if saved < START:
        return False
    balance = saved
    for multiplier in factors:
        balance -= payout
        if balance < START:
            return False
        balance *= multiplier
        if balance < START:
            return False
    return balance >= saved or not retain

def ceiling(saved, factors):
    """Maximum constant opening payment given all future after-cost returns."""
    F, A, cap = ONE, ZERO, saved - START
    for multiplier in factors:
        if multiplier == ZERO:
            return -ONE, -ONE
        A += ONE / F
        cap = min(cap, (saved - START/F) / A)
        F *= multiplier
        cap = min(cap, (saved - START/F) / A)
    return min(cap, (saved - saved/F) / A), cap

def indexed(saved, factors, elapsed):
    # A single miss disqualifies both full and retained. No need for terminal cash if missed.
    bal = saved
    for i, growth in enumerate(factors,elapsed):
        if bal < (START + TARGET) * INFLATION[i]:
            return False, False
        bal = (bal - TARGET*INFLATION[i])*growth
    return True, bal>=saved*INFLATION[len(factors)]

def evaluate(saving, spending, cost):
    fee, drag = CHARGES[cost]
    assert len(saving)%12 == 0 and len(saving) and len(spending)
    issued = START / (ONE + fee)
    yearly = [prod(saving[i:i+12],start=ONE) for i in range(0,len(saving),12)]
    price = (ONE - fee) * (ONE - drag) ** len(saving)
    saved = issued * price * prod(yearly,start=ONE)
    no_winner = yearly.copy()
    if max(yearly) > ONE:
        no_winner[yearly.index(max(yearly))] = ONE
    shocked = issued * price * prod(no_winner,start=ONE)
    future = tuple(m * (ONE-drag) for m in spending)
    normal, altered = trial(saved,future), trial(shocked,future)
    keep, spend = ceiling(saved,future)
    assert normal.both == (keep >= TARGET)
    assert normal.guarded == (spend >= TARGET)
    for limit, retain in [(keep,True),(spend,False)]:
        if limit >= ZERO:
            assert straight(saved,future,max(ZERO,limit-CENT),retain)
            assert not straight(saved,future,limit+CENT,retain)
        else:
            assert not straight(saved,future,ZERO,retain)
    return normal, altered, keep, spend, *indexed(saved,future,len(saving))

def mid(items):
    items = list(items)
    return float(median(items)) if items else None

def reduce_records(records, excluded):
    accounts = [row[0] for row in records]
    no_best = [row[1] for row in records]
    caps = [row[2] for row in records]
    core = dict(n=len(records), skipped=excluded,
                median_saved=mid(r.saved for r in accounts),
                median_paid=mid(r.paid for r in accounts),
                full=sum(r.full for r in accounts),retained=sum(r.kept for r in accounts),
                floor=sum(r.guarded for r in accounts),joint=sum(r.both for r in accounts),
                below=sum(r.end < START for r in accounts),median_end=mid(r.end for r in accounts),
                median_profit=mid(r.profit for r in accounts),
                best_year_full=sum(r.full for r in no_best),
                best_year_retained=sum(r.kept for r in no_best),
                capacity=mid(max(ZERO,v) for v in caps),zero=sum(v < ZERO for v in caps),
                unimpaired=sum(r.kept and r.minimum >= r.saved for r in accounts),
                spend_capacity=mid(max(ZERO,r[3]) for r in records),
                indexed_full=sum(r[4] for r in records),indexed_retained=sum(r[5] for r in records))
    recovered = [r for r in accounts if r.kept and r.minimum < r.saved]
    losses = [(ONE - r.minimum/r.saved)*100 for r in recovered]
    failures = [r.saved-r.end for r in accounts if r.full and not r.kept]
    risk = dict(**core,full_but_depleted=len(failures),median_depletion_if_depleted=mid(failures),
                retained_after_dip=len(recovered),median_dip_percent_if_recovered=mid(losses),
                max_dip_percent_if_recovered=float(max(losses)) if losses else None,
                only_zero_possible=sum(v == ZERO for v in caps),
                positive_caps=sum(v > ZERO for v in caps),
                ceiling_ge_target=sum(v>=TARGET for v in caps),
                max_capacity=float(max([ZERO]+caps)))
    assert risk["ceiling_ge_target"] == core["joint"]
    return core, risk

def form_series(raw, size, portfolio):
    corners = GROUPS[portfolio]
    desired = [idx for idx,key in enumerate(raw["labels"]) if
               (size=="both" or size==key[0]) and (corners is None or key[1:]==corners)]
    assert len(desired) == (16 if corners is None else 1) * (2 if size=="both" else 1)
    return [ONE + sum(row[i] for i in desired)/(100*len(desired)) if row is not None else None
            for row in raw["returns"]]

def study(raw):
    totals, tests, counters = {}, {}, Counter()
    for size in ("both","small","big"):
        for portfolio in GROUPS:
            factors = form_series(raw, size, portfolio)
            for saving, spending in WINDOWS:
                jan = [(i,stamp//100) for i,stamp in enumerate(raw["months"])
                       if stamp%100==1 and i+saving+spending<=len(factors)]
                for charges in CHARGES:
                    observations = {}
                    for i,year in jan:
                        cashflow = factors[i:i+saving+spending]
                        if None in cashflow:
                            continue
                        results = evaluate(cashflow[:saving],cashflow[saving:],charges)
                        observations[year] = results
                        counters["model_schedules_including_size_controls"]+=1
                        counters["threshold_comparisons"]+=2
                        counters["cashflow_bound_tests"]+=2+sum(v>=ZERO for v in results[2:4])
                        counters["monthly_identity_checks"]+=2*spending
                    for era,first in (("all",0),("later",2000)):
                        launches = [year for _,year in jan if year>=first]
                        if not launches:
                            continue
                        included = [observations[y] for y in launches if y in observations]
                        base,audit = reduce_records(included,len(launches)-len(included))
                        key = f"{saving}/{spending}/{era}/{portfolio}/{charges}"
                        if size=="both":
                            totals[key] = base
                        tests[f"{size}/{key}"] = audit
    return totals, tests, counters
