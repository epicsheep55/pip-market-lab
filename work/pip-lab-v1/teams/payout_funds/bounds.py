"""PIP-284. Private retrospective upper bounds for the selected fund series."""
from decimal import Decimal, ROUND_HALF_UP, localcontext
from fractions import Fraction as F
from hashlib import sha256
from itertools import combinations
import json
from study import FUNDS, START, ROOT, CAP, NEED, prices, events, mult, month_ends, dump, levels, factors

capital, bill = int(CAP), int(NEED)
names = (*FUNDS, "USD")
months = list(month_ends(START,16))
idx = list(range(len(names)))


def decimal(x, digits=2):
    v = F(x)
    with localcontext() as ctx:
        ctx.prec = 50
        d = Decimal(v.numerator)/v.denominator
        return float(d.quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP))


def exact(x):
    return {"rounded": decimal(x,10), "fraction":str(F(x))}


def dot(a,b):
    return sum(x*y for x,y in zip(a,b,strict=True))


def fixed(when):
    result = {}
    for s in FUNDS:
        unit = F(capital) / F(prices[s, START][0])
        cash, due = F(0), F(0)
        for ex, (_,pay,amt) in events[s].items():
            if START < ex <= when:
                ent = F(amt) * F(mult(s, START, ex)) * unit
                if pay <= when:
                    cash += ent
                else:
                    due += ent
        mark = prices.get((s, when))
        residual = None if not mark else unit*F(mark[0])*F(mult(s,START,when))
        result[s] = (cash, due, residual)
    result["USD"] = (F(0),F(0),F(capital))
    return result


def zero_cost_march():
    out = {}
    for s, (cash, due, residual) in fixed(months[2]).items():
        net = cash+due+residual
        out[s] = dict(received=decimal(cash),due=decimal(due),residual=decimal(residual),
                      retained_wealth=decimal(net),profit=decimal(net-capital))
    return out


def equalize(matrix):
    """Solve row_i times weights = same value, with weights summing to 1."""
    size = len(matrix)
    work = [[F(1)]*(size+1)]
    for row in matrix[1:]:
        work.append([a-b for a,b in zip(row,matrix[0],strict=True)]+[F(0)])
    for i in range(size):
        pivot = next((j for j in range(i,size) if work[j][i]),None)
        if pivot is None:
            return None
        work[i], work[pivot] = work[pivot], work[i]
        denom = work[i][i]
        work[i] = [v/denom for v in work[i]]
        for j in range(size):
            if i != j and work[j][i]:
                remove = work[j][i]
                work[j] = [v-remove*b for v,b in zip(work[j],work[i],strict=True)]
    return [r[-1] for r in work]


def verify_bound(coeffs, ids, weights, active, dual):
    assert sum(weights)==sum(dual)==1 and min(*weights,*dual)>=0
    achieved = [dot([row[i] for i in ids],weights) for row in coeffs]
    ceilings = [dot([coeffs[j][i] for j in active], dual) for i in idx]
    # A fixed choice of fund weights achieves the minimum of its row capacities.
    # A convex combination of constraints gives an upper bound for all choices.
    # Exact equality proves the upper bound is attained in the idealized model.
    assert min(achieved)<=max(ceilings)
    return min(achieved),max(ceilings),achieved,ceilings


def bound(include):
    rows, labels = [], []
    for j, last in enumerate(months[:12],1):
        f = fixed(last)
        rows.append([f[s][0]/j for s in names])
        labels.append(last[:7])
    rows.append([(x + (y if include else 0) + z - capital)/12 for x,y,z in f.values()])
    labels.append("capital")
    for k in range(1,len(names)+1):
        for ids in combinations(idx,k):
            for active in combinations(range(len(rows)),k):
                reduced = [[rows[j][i] for i in ids] for j in active]
                weights = equalize(reduced)
                if not weights or min(weights)<=0:
                    continue
                dual = equalize(list(zip(*reduced,strict=True)))
                if not dual or min(dual)<=0:
                    continue
                lo,hi,test,cols = verify_bound(rows, ids, weights, active, dual)
                if lo == hi:
                    return dict(include_unpaid_in_capital=include, optimum=exact(lo),
                         largest_whole_cent_equal_draw=(lo*100//1)/100,
                         mathematical_witness={names[i]:exact(w) for i,w in zip(ids,weights,strict=True)},
                         constraint_combination={labels[j]:exact(y) for j,y in zip(active,dual,strict=True)},
                         witness_capacities={l:decimal(x,6) for l,x in zip(labels,test,strict=True)},
                         all_choice_upper_bounds={k:decimal(x,6) for k,x in zip(names,cols,strict=True)},
                         capacity_table={l:{k:exact(x) for k,x in zip(names,r,strict=True)}
                                        for l,r in zip(labels,rows,strict=True)})
    raise ValueError("No exact certificate. Do not report a numeric bound.")


def factor(s, prev, end, case):
    if s == "USD":
        return F(1)
    a,b = prev[:7], end[:7]
    if b in levels[s]:
        current, prior = F(levels[s][b]), F(levels[s][a])
        g = current / prior
        upper = (2*current+1)/(2*prior-1)
    else:
        g = F(factors[s][b])
        upper = g+F(5,100000)
    return {"central":g,"rounded_high":upper,"plus_half_point":g+F(1,200)}[case]


def hindsight(case):
    cash, untouched, paid = F(capital), F(capital), F(0)
    miss = breach = None
    prev = START
    result, rows = {}, []
    checks = 0
    min_level = None
    hurdle = F(0)
    for j, end in enumerate(months,1):
        vector = {s:factor(s,prev,end,case) for s in names}
        g = max(vector.values())
        before = cash * g
        untouched *= g
        draw = min(bill,before)
        cash = before-draw
        paid += draw
        checks += int(draw==bill)
        if miss is None and draw<bill:
            miss = end[:7]
        if breach is None and cash<capital:
            breach = end[:7]
        min_level = min(min_level or (cash,end[:7]), (cash,end[:7]))
        # Extra check. With a level draw L, unconstrained terminal wealth equals
        # untouched - L * hurdle. At L = bill, clamp it to zero after exhaustion.
        hurdle = hurdle*g+1
        assert cash == max(F(0),untouched - bill*hurdle)
        rows.append(dict(case=case, month=end[:7], largest_factor_source=max(vector,key=vector.get),
            **{s+"_pct":decimal((f-1)*100,8) for s,f in vector.items()},
            untouched=decimal(untouched), net_before=decimal(before), payment=decimal(draw),
            remaining=decimal(cash), maximum_level_draw_for_this_close=decimal((untouched-capital)/hurdle,6)))
        if j in (12,16):
            result[str(j)]=dict(untouched=decimal(untouched), bills_paid=checks, cash_paid=decimal(paid),
                       first_short=miss,first_below_40k=breach, net_remaining=decimal(cash),
                       low=decimal(min_level[0]), low_month=min_level[1])
        prev = end
    return result, rows


def main():
    sources = ["BoundsPlan.md","bounds.py","Summary.json","study.py"]
    hashes = {k:sha256((ROOT/k).read_bytes()).hexdigest() for k in sources}
    old = json.loads((ROOT/"Summary.json").read_text(encoding="utf-8"))
    for k,v in old["hashes"].items():
        assert sha256((ROOT/k).read_bytes()).hexdigest() == v
    out=dict(authorization=False,post_observation=True,investor_costs_included=False,
             fractions_allowed=True,hashes=hashes,march=zero_cost_march(),
             paid_only=bound(False),allow_final_receivable=bound(True),hindsight={})
    ledger=[]
    for case in ("central","rounded_high","plus_half_point"):
        out["hindsight"][case], temp = hindsight(case)
        ledger.extend(temp)
    dump("BestMonth.csv",ledger)
    (ROOT/"Bounds.json").write_text(json.dumps(out,indent=2)+"\n",encoding="utf-8")
    show={k:out[k] for k in ("march","hindsight")}
    for k in ("paid_only","allow_final_receivable"):
        show[k]={i:v for i,v in out[k].items() if i!="capacity_table"}
    print(json.dumps(show,indent=2))


if __name__=="__main__":
    main()
