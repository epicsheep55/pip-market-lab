"""Exact certificates for D. No lead results, optimization libraries or network."""
from reproduce import UNIVERSE, CASH, Q, K, D, P, H, L, BASE, native
from hashlib import sha256
import json


def cap(path, terminal):
    return (1-terminal/path[-1])/sum(1/x for x in path)


def table(side, shift, T):
    names = sorted(UNIVERSE)
    return {CASH: [K]*T, **{s:[K*(1-side)**2*(x+shift)/(L[s][0]-shift)
                                for x in L[s][1:T+1]] for s in names}}


def envelope(B, F, early):
    """Attain the upper bound with separate hindsight lots.

    Each lot is either idle cash or an earmarked fraction held in a single
    name from date 0 until sold. Manage proceeds only after the chosen sale.
    """
    T = len(B[CASH])
    chosen = []
    for t in range(1,T+1):
        offers = [(K,CASH,0)]
        for name,marks in B.items():
            if name == CASH:
                continue
            for u in (range(1,t+1) if early else [t]):
                offers.append((marks[u-1],name,u))
        chosen.append(max(offers, key=lambda v:v[0]))
    path = [v[0] for v in chosen]
    p = cap(path,F)
    sold_to_cash = [Q(0)]*(T+1)
    opening_costs = []
    assignments = []
    for t,(mark,name,sale) in enumerate(chosen,1):
        liability = p+int(t==T)*F
        original = K*liability/mark
        assert 0 <= sale <= t and (early or sale == t or name == CASH)
        opening_costs.append(original)
        value = original if not sale else original*B[name][sale-1]/K
        assert value == liability
        sold_to_cash[sale] += value
        assignments.append([D[t],name,D[sale],original])
    assert sum(opening_costs) == K
    cash_balance = sold_to_cash[0]
    for sale in sold_to_cash[1:]:
        cash_balance += sale-p
        assert cash_balance>=0
    assert cash_balance == F
    requirement = sum(K*P/mark for mark in path) + K*F/path[-1]
    return dict(max_payment=p,original_dollars_required_at_4000=requirement,
                payment_4000_feasible=requirement<=K,assignments=assignments)


def mix_certificate(B,F):
    """Proportional sales only. Each initial weight vector selects one path z.

    Required fraction h at a specified p is sum((p+terminal_due)/z). It is
    convex in the weights. If h(z)=1, the tangent implies h(y)>=1+d for all
    choices y, d the minimum directional derivative toward a simplex vertex.
    For F=0 and d<0 this yields the rigorous payment ceiling p/(1+d).
    """
    n,c=B["NVDY"],B["CONY"]
    T=len(n)
    def blend(theta):
        return [x*(1-theta)+y*theta for x,y in zip(n,c)]
    theta=Q(0)
    if F==0 and T in (12,16):
        lo,hi=Q(0),Q(1)
        for _ in range(32):
            theta=(lo+hi)/2
            path=blend(theta)
            slope=sum((x-y)/z**2 for x,y,z in zip(n,c,path))
            if slope<0:
                lo=theta
            else:
                hi=theta
    path=blend(theta)
    p=cap(path,F)
    due=[p for _ in path]
    due[-1]+=F
    assert sum(q/x for q,x in zip(due,path))==1
    derivatives={s:sum(q*(x-y)/x**2 for q,x,y in zip(due,path,z)) for s,z in B.items()}
    d=min(derivatives.values())
    if d<0:
        assert F==0
        upper=p/(1+d)
    else:
        upper=p
    # This certifies the displayed cent without relying on floating-point
    # optimizer tolerances, even in the two interior-weight cases.
    assert round(p,2)==round(upper,2) and upper-p<Q(1,100000)
    remaining=Q(1)
    marks=[]
    for x in path:
        remaining-=p/x
        assert remaining>=0
        marks.append(remaining*x)
    assert marks[-1]==F
    return dict(achievable=p,upper=upper,exact_vertex=d==0,
                NVDY_weight=1-theta,CONY_weight=theta,
                min_shift=d,other_shift_min=min(v for s,v in derivatives.items()
                        if s not in ({"NVDY","CONY"} if theta else {"NVDY"})),
                worst_midperiod=min(marks[:-1]),terminal=marks[-1],
                below_principal=[D[i] for i,m in enumerate(marks,1) if m<K],
                standalone_nvdy=cap(n,F),directional_derivatives=derivatives)


def main():
    rows = []
    for bp in [0,10,50]:
        for delta in [Q(0),H]:
            for T in [12,16,24]:
                B=table(Q(bp,10000),delta,T)
                for F in [K,Q(0)]:
                    p=mix_certificate(B,F)
                    ontime=envelope(B,F,False)
                    early=envelope(B,F,True)
                    assert p["achievable"]<=ontime["max_payment"]<=early["max_payment"]
                    if F==K or T==24:
                        assert early["max_payment"]<P
                    row=dict(bp=bp,level_shift=delta,T=T,terminal=F,
                             proportional=p,due_date=ontime,early_sale=early)
                    rows.append(row)
                    if (bp==0 and delta==H) or (bp==10 and not delta):
                        print(bp,delta,T,F,*[round(float(z),5) for z in
                            [p["achievable"],p["upper"],ontime["max_payment"],early["max_payment"],
                             p["CONY_weight"],p["worst_midperiod"],early["original_dollars_required_at_4000"]]])
    result=dict(cases=rows,hashes={f:sha256((BASE/f).read_bytes()).hexdigest()
                                   for f in ["limits.py","reproduce.py","Filed.txt","FY24.txt"]})
    (BASE/"Certificates.json").write_text(json.dumps(native(result),indent=2)+"\n",encoding="utf8")


if __name__=="__main__":
    main()
