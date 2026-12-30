"""PIP-364. Exact intervals and direct comparisons using only prior close prices."""
import ast
from collections import Counter, namedtuple
from datetime import datetime, UTC
from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR, getcontext
from fractions import Fraction as F
from hashlib import sha256
from math import ceil, floor
from types import SimpleNamespace

NAMES = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
EXTRAS = (0, 200)
START = int(datetime(2025,8,1,tzinfo=UTC).timestamp())
END = int(datetime(2026,12,1,tzinfo=UTC).timestamp())
REVIEWS = tuple(range(START,END,21600))
assert len(REVIEWS) == 1948


def date(t):
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def archived_fit(lab):
    """Use only the four pinned arithmetic functions. No other historical code runs."""
    replay = lab/"teams/quantity_hold/replay.py"
    fit = lab/"runs/brief29/margin/check.py"
    namespace = dict(D=D, ONE=D(1), FEE=D(".001"), CEILING=D(".82"), LIMIT=D(".62"),
                     FLOOR=D(".42"), STOP=D(".85"), ROUND_CEILING=ROUND_CEILING,
                     ROUND_FLOOR=ROUND_FLOOR)
    for file,names in ((replay,("terms","ticked","bounds")), (fit,("fit",))):
        body = ast.parse(file.read_bytes()).body
        pieces = [n for n in body if type(n) is ast.FunctionDef and n.name in names]
        assert tuple(n.name for n in pieces) == names and not any(n.decorator_list for n in pieces)
        exec(compile(ast.Module(body=pieces,type_ignores=[]),str(file),"exec"),namespace)
        if file == replay:
            namespace["v"] = SimpleNamespace(**namespace)
            namespace["v"].Ticket = namedtuple("Ticket","cap price units principal debit stress refused")
    assert namespace["terms"](D(8)) == D(".62")
    return namespace["fit"]


def proof(rule, extra):
    """A closed-form alternative to the specialist's general quotient-block method.

    Three or more affordable steps always clear the principal floor here. The
    selected amount exceeds n/(n+1) times the continuous budget, hence 3/4
    of that budget for n >= 3. For k >= 2 the stress tick is at least k/2.
    Funds and quote minima cannot bind once the 42-cent check passes.
    """
    t, s = F(rule["tick"]), F(rule["step"])
    budget = F(620_000-extra,1_001_000)
    threshold = F(42,100)
    assert F(3,4)*budget > threshold
    assert max(rule["quote_min"],rule["min_funds"]) <= threshold/2
    assert rule["quote_max"] > budget
    min_n, max_n = ceil(F(rule["minimum"])/s), floor(F(rule["maximum"])/s)
    assert max_n >= 3
    a = budget/(s*t)
    out = []
    for n in (3,2,1):
        begin = max(2, floor(a/(max_n+1 if n == 3 else n+1))+1)
        finish = floor(a/max(min_n,n))
        if n != 3:
            if n < min_n:
                continue
            begin = max(begin,ceil(threshold/(s*t*n)))
        if begin <= finish:
            if out and begin <= out[-1][1]+1:
                out[-1][1] = finish
            else:
                out.append([begin,finish])
    # For a rounded buy tick k, the admissible raw close is (k-1, k] * tick / 1.001.
    exact = [(F(lo-1)*t*1000/1001,F(hi)*t*1000/1001) for lo,hi in out]
    cents = []
    for left,right in exact:
        lo,hi = floor(100*left)+1, floor(100*right)
        if lo <= hi:
            if cents and lo <= cents[-1][1]+1:
                cents[-1] = (cents[-1][0],hi)
            else:
                cents.append((lo,hi))
    return exact,cents


def classes(result):
    floor_fail,base = result["below_floor"],result["below_base"]
    if floor_fail and base:
        return "both"
    if floor_fail:
        return "floor_only"
    if base:
        return "base_only"
    return result["status"]


def price_proof(time,price,rule,extra,detail):
    return dict(decision=date(time),label=date(time-3600),close=str(price),entry_tick_value=str(detail["buy"]),
                steps=detail["n"],quantity=str(detail["n"]*rule["step"]),minimum=str(rule["minimum"]),
                principal=str(detail["principal"]),first=detail["status"],extra=extra)


def summarize(feed,name,prices,rule,extra,fit,mods,window):
    intervals = window["cents"]
    exact = window["raw_open_left_closed_right"]
    ticket = SimpleNamespace(**rule)
    checks, groups, rescued, lost, examples, denied = Counter(),Counter(),Counter(),Counter(),{},{}
    mask = []
    stamped = sha256()
    raw_levels = {}
    crit = mods["critic"]["original"]
    for d in REVIEWS:
        p = prices[d]
        assert type(p) is D and p.is_finite() and p > 0
        stamped.update(f"{d},{p}\n".encode("ascii"))
        # Scoring is deterministic for a repeated price, but every decision counts.
        if p not in raw_levels:
            row = mods["efficiency"]["evaluate"](p,rule,extra)
            effects = mods["churn"]["effects"](p,rule,extra)
            raw_levels[p] = (row,effects)
        detail,flags = raw_levels[p]
        verdict = detail["status"]=="ok"
        literal = fit(D(8),p,ticket,D(extra)/1_000_000)
        assert verdict == (literal is not None) == crit(p,rule,extra) == flags["original"]
        assert verdict == any(a<p<=b for a,b in exact), (feed,name,p,extra,detail)
        if literal:
            assert literal.units == detail["n"]*rule["step"] and literal.price == detail["buy"]
            assert literal.principal == detail["principal"] and literal.stress == detail["stress"]
        else:
            denied[d]=p
        mask.append(int(verdict))
        checks[detail["status"]]+=1
        cause=classes(detail)
        groups[cause]+=1
        if cause not in examples:
            examples[cause]=price_proof(d,p,rule,extra,detail)
        for label,result in flags.items():
            if label=="original":
                continue
            rescued[label]+=int(result and not verdict)
            lost[label]+=int(verdict and not result)
            if result and not verdict and label not in examples:
                examples[label]=price_proof(d,p,rule,extra,detail)
    assert sum(checks.values())==sum(groups.values())==len(mask)==len(REVIEWS)
    assert sum(mask)+len(denied)==len(mask)
    nearest=mods["separation"]["nearest"](denied,intervals)
    if nearest:
        # Direct comparison with every interval's clamped cent neighbors.
        def candidates(p):
            for lo,hi in intervals:
                for near in (floor(p*100),ceil(p*100)):
                    yield max(lo,min(hi,near))
        delta,time,cents=min((abs(p-D(n)/100),d,n) for d,p in denied.items() for n in candidates(p))
        assert (time,cents)==(nearest["decision"],nearest["closest_cents"])
        assert D(nearest["change"]) == D(cents)/100-denied[time]
        assert nearest["below"]+nearest["above"]+nearest["gap"]==len(denied)
        assert crit(D(cents)/100,rule,extra)
        nearest["utc"]=date(time)
    return dict(feed=feed,symbol=name,extra_micro=extra,decisions=len(REVIEWS),
                accepted=sum(mask),refused=len(denied),ordered=dict(checks),overlap=dict(groups),
                without_one_component=dict(rescued),new_failures=dict(lost),nearest=nearest,
                example=examples,closes_sha256=stamped.hexdigest(),mask_sha256=sha256(bytes(mask)).hexdigest(),
                minimum_observed=str(min(prices.values())),maximum_observed=str(max(prices.values()))),mask


def analyze(lab, rules, mods):
    getcontext().prec=50
    fit=archived_fit(lab)
    windows={}
    controls=0
    for s,r in rules.items():
        for extra in EXTRAS:
            exact,cents=proof(r,extra)
            actual=mods["range_room"]["intervals"](r,extra)
            assert cents==actual and len(cents)>0,(s,cents,actual)
            count=mods["critic"]["challenge"](r,extra,cents)
            assert type(count) is int and count>0
            controls+=count
            for lo,hi in cents:
                for cp,expected in ((lo-1,False),(lo,True),(hi,True),(hi+1,False)):
                    if cp>0:
                        q=fit(D(8),D(cp)/100,SimpleNamespace(**r),D(extra)/1_000_000)
                        assert (q is not None)==expected,(s,extra,cp)
            windows[s,extra]=dict(symbol=s,extra_micro=extra,raw_open_left_closed_right=exact,
                                  cents=cents,cent_checks=count)
    lines=[]
    masks={}
    for feed,owner in (("kucoin","impulse"),("binance","reversal")):
        close=mods[owner]["load"](lab)
        assert set(close)==set(NAMES)
        for s in NAMES:
            assert tuple(sorted(close[s])) == REVIEWS
            for extra in EXTRAS:
                detail,mask=summarize(feed,s,close[s],rules[s],extra,fit,mods,windows[s,extra])
                lines.append(detail)
                masks[feed,s,extra]=mask
                if extra:
                    old=masks[feed,s,0]
                    assert sum(a>b for a,b in zip(old,mask))==detail["without_one_component"]["no_extra"]
                    assert sum(a<b for a,b in zip(old,mask))==detail["new_failures"]["no_extra"]
        del close
    matched=[]
    for s in NAMES:
        for extra in EXTRAS:
            k,b=masks["kucoin",s,extra],masks["binance",s,extra]
            matched.append(dict(symbol=s,extra_micro=extra,both=sum(x and y for x,y in zip(k,b)),
                                neither=sum(not(x or y) for x,y in zip(k,b)),
                                kucoin_only=sum(x>y for x,y in zip(k,b)),
                                binance_only=sum(x<y for x,y in zip(k,b))))
    return dict(rows=lines,intervals=list(windows.values()),cross_check=matched,boundary_checks=controls,
                symbol_feed_times=2*len(NAMES)*len(REVIEWS),fee_comparisons=sum(x["decisions"] for x in lines))
