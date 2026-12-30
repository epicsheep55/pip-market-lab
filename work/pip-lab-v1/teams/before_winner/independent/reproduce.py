"""PIP-285 independent A-D replay. Python 3.12, standard library only.

Inputs are deliberately separate, manually transcribed SEC tables.
No account, network access, external code or lead scores are needed.
"""
from datetime import date, timezone, datetime
from fractions import Fraction as Q
from itertools import accumulate
from pathlib import Path
from hashlib import sha256
import calendar
import json

BASE = Path(__file__).resolve().parent
K = Q(40000)
P = Q(4000)
H = Q(1, 2)
RATE_TOL = Q(1, 20000)
CASH = "cash"
UNIVERSE = "TSLY APLY NVDY AMZY FBY GOOY NFLY CONY MSFO DISO XOMO JPMO AMDY PYPY SQY MRNY".split()
assert len(set(UNIVERSE)) == 16


def parse(filename, annual_columns, n):
    header, *lines = (BASE / filename).read_text("ascii").splitlines()
    months = header.split()[1 + annual_columns:]
    assert len(months) == n
    expected = [(2023 + (9 + t) // 12, 1 + (9 + t) % 12) for t in range(n)]
    assert months == [f"{yr}-{m:02}" for yr, m in expected]
    dates = [date(yr, m, calendar.monthrange(yr, m)[1]).isoformat() for yr, m in expected]
    levels, rates = {}, {}
    for line in lines:
        name, *values = line.split()
        assert name not in levels
        rates[name] = [1 + Q(r) / 100 for r in values[:annual_columns]]
        levels[name] = list(map(int, values[annual_columns:]))
        assert len(levels[name]) == n and min(levels[name]) > 0
    assert set(levels) == set(UNIVERSE)
    return dates, levels, rates


D, L, R = parse("Filed.txt", 2, 25)
D24, L24, R24 = parse("FY24.txt", 1, 13)
assert D24 == D[:13]
assert all(L24[s] == L[s][:13] and R24[s][0] == R[s][0] for s in UNIVERSE)
winner = min(UNIVERSE, key=lambda s: (-R24[s][0], s))
others = [s for s in UNIVERSE if s != winner]
second = min(UNIVERSE, key=lambda s: (-R[s][1], s))
assert winner == "NVDY" and second == "TSLY"


def check_rounding():
    """Both fiscal returns must fit the same true Oct 2024 level."""
    rows = {}
    for s in UNIVERSE:
        a, b, c = L[s][::12]
        r, u = R[s]
        lo = max(b-H, (a-H)*(r-RATE_TOL), (c-H)/(u+RATE_TOL))
        hi = min(b+H, (a+H)*(r+RATE_TOL), (c+H)/(u-RATE_TOL))
        assert hi > lo
        rows[s] = dict(shared_oct24_low=lo, shared_oct24_high=hi,
                       annual_deltas_pp=[100*(Q(b, a)-r), 100*(Q(c, b)-u)])
    return rows


def avg(values):
    v = list(values)
    return sum(v) / len(v)


def fiscal(g1, g12):
    return dict(end12=g1, end24=g12, gain1=g1-K, gain2=g12-g1,
                total=g12-K, meets_first=g1 >= K+12*P,
                meets_second=g12-g1 >= 12*P, meets_both=g1 >= K+12*P and g12-g1 >= 12*P,
                meets_total=g12 >= K+24*P)


def annual(side):
    """Gross multipliers include internal expenses and reinvested distributions."""
    net = 1 - side
    holdings = {s: fiscal(K*net*r*net, K*net*r*u*net) for s, (r, u) in R.items()}
    def combine(names):
        return fiscal(*(avg(holdings[s][k] for s in names) for k in ("end12", "end24")))
    out = dict(all=combine(UNIVERSE), ex_best=combine(others), cash=fiscal(K, K))
    holdings["OARK"] = fiscal(K*net*Q("1.2085")*net, K*net*Q("1.2085")*Q("1.5368")*net)
    out["ineligible_OARK_added"] = combine([*UNIVERSE, "OARK"])
    del holdings["OARK"]
    out["single"] = holdings
    out["oracle"] = fiscal(holdings[winner]["end12"], holdings[winner]["end12"]*net*R[second][1]*net)
    out["small_fractional"] = [K0*8/K for K0 in [out["all"]["end12"],out["all"]["end24"]]]
    out["targets_or_losses"] = {k: [s for s in UNIVERSE if holdings[s][k]] for k in
                                ("meets_first", "meets_second", "meets_both", "meets_total")}
    out["losses"] = {k:[s for s in UNIVERSE if holdings[s][k] < 0] for k in ("gain1","gain2","total")}
    out["best"] = {k: max(UNIVERSE,key=lambda s:holdings[s][k]) for k in ("gain1","gain2","total")}
    out["winner_weights"] = {}
    for key, target in [("gain1",12*P), ("gain2",12*P), ("total",24*P)]:
        rest = out["ex_best"][key]
        lift = holdings[winner][key] - rest
        assert lift > 0
        min_wt = (target-rest) / lift
        out["winner_weights"][key] = dict(raw_required=min_wt, possible=min_wt<=1)
    return out


def favorable_annual():
    results = {}
    for s,(r,u) in R.items():
        high = r+RATE_TOL
        inc = u-1+RATE_TOL
        # An adverse FY25 return is least damaging on the smallest FY24 base.
        base = high if inc >= 0 else r-RATE_TOL
        results[s] = dict(gain1=K*(high-1),gain2=K*base*inc,total=K*(high*(u+RATE_TOL)-1))
    best = {k:max((v[k],s) for s,v in results.items()) for k in ["gain1","gain2","total"]}
    assert best["gain2"][0] < P*12 and best["total"][0] < P*24
    return best


def path_stats(values, start=0):
    assert len(values) == 25
    peak = values[start]
    losses, hits, changes, drawdowns = [], [], {}, {}
    for t in range(start+1,25):
        v = values[t]
        change = v-values[t-1]
        changes[D[t]] = change
        if change >= P:
            hits.append(D[t])
        if change < 0:
            losses.append(D[t])
        peak = max(peak,v)
        drawdowns[D[t]] = (v/peak-1)*100
    low = min(changes,key=changes.get)
    trough = min(drawdowns,key=drawdowns.get)
    return dict(start=values[start],end=values[-1],net=values[-1]-values[start],
                hits=hits,losses=losses,worst=(low,changes[low]),drawdown_pct=(trough,drawdowns[trough]),
                marks=[values[t] for t in (12,15,16,24)],fiscal=fiscal(values[12],values[24]))


def simulate(side, names, *, switch=None, mode=None, preserve=False):
    """Units are fractions of each report's total-return illustration.

    For withdrawals, reduce units by the proportion sold. Each payment is net
    of that sale's friction. Unspent units incur no interim sale charge.
    """
    net = 1-side
    cash = K if not names else Q(0)
    units = {s: K*net/len(names)/L[s][0] for s in names}
    marks, payments = [K], []
    def liquidation(t):
        return cash + sum(q*L[s][t]*net for s,q in units.items())
    turnover = Q(0)
    friction = Q(0)
    for t in range(1,25):
        value = liquidation(t)
        if mode == "withdraw":
            demand = min(P, max(Q(0), value - (K if preserve else Q(0))))
            sold = demand/value if value else Q(0)
            cash *= 1-sold
            for s in units:
                units[s] *= 1-sold
            assert liquidation(t)+demand == value
            payments.append(demand)
        marks.append(liquidation(t))
        if t == 15 and switch:
            # Retain winner shares already owned. Reinvest only the sale proceeds
            # from the other positions, plus any flat cash held from inception.
            turnover = sum(q*L[s][t] for s,q in units.items() if s != switch)
            direct = units.get(switch,Q(0))
            new = (turnover*net+cash)*net / L[switch][t]
            units = {switch: direct+new}
            cash = Q(0)
            friction = marks[t]-liquidation(t)
            # Jan is the pre-conversion close. Charge the change in February.
    rec = dict(marks=marks)
    if mode != "withdraw":
        rec.update(full=path_stats(marks), last9=path_stats(marks,15), gross_turned=turnover,
                   conversion_mark_drag=friction)
    else:
        rec.update(payments=payments,first_miss=next((D[i+1] for i,p in enumerate(payments) if p<P),None),
                   exhausted=next((D[i] for i,m in enumerate(marks) if not m),None))
        for year in [1,2]:
            start,stop=(year-1)*12,year*12
            paid = payments[start:stop]
            rec[f"year{year}"]=dict(paid=sum(paid),full=sum(v==P for v in paid),misses=sum(v<P for v in paid),
                                    end=marks[stop],profit=sum(paid)+marks[stop]-marks[start],
                                    principal_gap=max(Q(0), K-marks[stop]))
        rec.update(cash_paid=sum(payments),end=marks[-1],wealth=sum(payments)+marks[-1],
                   net=sum(payments)+marks[-1]-K,lowest=min(marks))
    return rec


def paths(side):
    holds = {"basket":UNIVERSE, "without_winner":others, "cash":[], **{s:[s] for s in UNIVERSE}}
    a = {label:simulate(side,names) for label,names in holds.items()}
    switches = {s:simulate(side,UNIVERSE,switch=s) for s in UNIVERSE}
    assert all(r["marks"][:16] == a["basket"]["marks"][:16] for r in switches.values())
    b = dict(switches=switches, cash_to_winner=simulate(side,[],switch=winner),
             ranking=sorted(UNIVERSE,key=lambda s:(-switches[s]["marks"][-1],s)))
    c = {label:{kept:simulate(side,names,mode="withdraw",preserve=(kept=="surplus"))
                for kept in ["surplus","unrestricted"]} for label,names in holds.items()
            if label in {"basket", winner, "cash"}}
    for key,modes in c.items():
        for case in modes.values():
            remaining=Q(1)
            for t,pay in enumerate(case["payments"],1):
                before = a[key]["marks"][t]
                remaining -= pay/before
                assert remaining*before == case["marks"][t]
    return dict(buy_hold=a,switch=b,withdraw=c)


def native(obj):
    if isinstance(obj, Q):
        return round(float(obj),10)
    if isinstance(obj, dict):
        return {k:native(v) for k,v in obj.items()}
    if isinstance(obj, (tuple,list)):
        return list(map(native,obj))
    return obj


def main():
    result = dict(fy24_winner=winner, fy25_rate_winner=second, favorable_annual=favorable_annual(),
                  rounding=check_rounding(),market_data="NAV total return illustrations only",
                  input_hashes={f:sha256((BASE/f).read_bytes()).hexdigest()
                                for f in ["Filed.txt","FY24.txt","reproduce.py"]},
                  dates=D)
    for bp in (0,10,50):
        side = Q(bp,10000)
        trial = result[str(bp)] = dict(annual=annual(side),**paths(side))
        print(bp, "annual", native(trial["annual"]["all"]))
        print("basket",native(trial["buy_hold"]["basket"]["full"]))
        print("switch leading four",native([(s,trial["switch"]["switches"][s]["last9"]["net"]) for s in trial["switch"]["ranking"][:4]]))
    (BASE/"Independent.json").write_text(json.dumps(native(result),indent=2)+"\n",encoding="utf8")


if __name__ == "__main__":
    main()
