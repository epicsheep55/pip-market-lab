"""Pure affordability checks for the frozen December 27 comparison.

Inputs are authenticated normalized readings from explicit releases only.
No application imports or external I/O. assess never returns economic output.
"""
from collections import Counter
from fractions import Fraction as F

METHOD = "a5e24830bfdb5d4d80e7b658f7a21b6e6b405a4dae15b7a47ea2cb2460c6c014"
SEAL = "62df45bc831301b345de7f8fc7d5391eed88d472208875ad25c18f1d211c37b9"
ORDER = tuple(f"{i}{suffix}" for i in range(2, 10) for suffix in "ab")
BASE, CAP, MINIMUM, CHARGE = 723662, 820000, 420000, 50000
HYPOTHESES = (0, 767350, 1521825)
Q, PPM, PAD = 1 << 64, 1_000_000, 100_000_000
TOKENS = ("JUP", "RAY", "PYTH")
U, W = "USDC", "WSOL"
BRIDGE = "WSOL-USDC"
POOLS = {f"{t}-{q}": (t,q) for t in TOKENS for q in (U,W)}
POOLS[BRIDGE] = (W,U)
ROUTES = {f"{t}-{kind}": ((U,t),) if kind == "direct" else ((U,W),(W,t))
          for t in TOKENS for kind in ("direct","via")}
FIELDS = set("ok t0 t1 d0 d1 fee tick spacing sqrt liquidity lower upper usable0 usable1".split())


class InvalidEvidence(ValueError):
    pass


def _require(condition, category):
    if not condition:
        raise InvalidEvidence(category)


def _u(value, bits=64, lower=1):
    return type(value) is int and lower <= value < (1 << bits)


def _verify_pool(key, p):
    _require(type(p) is dict and type(p.get("ok")) is bool, "pool status")
    if not p["ok"]:
        _require(set(p) == {"ok","why"} and type(p["why"]) is str
                 and 0 < len(p["why"].strip()) <= 1024, "unavailable record")
        return
    _require(set(p) == FIELDS and (p["t0"],p["t1"]) in (POOLS[key],POOLS[key][::-1]),
             "normalized pool")
    for n in ("0","1"):
        d = p["d"+n]
        _require(_u(d) and d == (9 if p["t"+n] == W else 6)
                 and _u(p["usable"+n]), "scale or vault")
    _require(_u(p["spacing"],16) and type(p["tick"]) is int and
             -(1<<31) <= p["tick"] < (1<<31) and _u(p["fee"],64,0)
             and p["fee"] < PPM, "metadata")
    _require(all(_u(p[k],128) for k in ("lower","upper","sqrt","liquidity"))
             and p["lower"] < p["upper"], "depth domain")


def _validate(frames):
    _require(type(frames) is dict and all(type(k) is str for k in frames)
             and set(frames) == set(ORDER[:len(frames)]), "release prefix")
    for slot, f in frames.items():
        _require(type(f) is dict and set(f) == {"slot","bank","clock","rent","pools"}
                 and f["slot"] == slot and f["rent"] is None, "frame binding")
        _require(type(f["pools"]) is dict and set(f["pools"]) == set(POOLS), "pool grid")
        for key, p in f["pools"].items():
            _verify_pool(key, p)
        no_bank = [p.get("why")=="no bank" for p in f["pools"].values()]
        if any(no_bank):
            _require(all(no_bank) and f["clock"] is None and f["bank"] is None,
                     "contradictory no-bank")
        else:
            _require(all(f[k] is None or _u(f[k]) for k in ("clock","bank")), "frame time")


def _has_bank(frame):
    return frame is not None and frame["clock"] is not None and frame["bank"] is not None


def _time(a,b):
    return _has_bank(a) and _has_bank(b) and b["bank"]>a["bank"] and (
        900 <= b["clock"]-a["clock"] <= 1140)


def _inside(p,x):
    return ((x-p["lower"]-1)*PAD >= p["lower"]
            and (p["upper"]-x-1)*PAD >= p["upper"])


def _spot(frame):
    if not _has_bank(frame):
        return None
    p = frame["pools"][BRIDGE]
    if not p["ok"] or not _inside(p, p["sqrt"]):
        return None
    s = p["sqrt"]
    return 1000 * (F(s,Q) if p["t0"] == W else F(Q,s)) ** 2


def _open(price,h):
    _require(type(price) is F and price>0 and type(h) is int and h in HYPOTHESES,
             "opening input")
    n = CHARGE + h
    exact = CAP - price*n/1000
    maximum = exact.numerator // exact.denominator
    return dict(maximum=maximum, difference=maximum-BASE,
                original_fits=BASE <= maximum,
                original_threshold=F((CAP-BASE)*1000,n),
                stake=min(BASE,maximum) if maximum >= MINIMUM else None)


def _guard_limit(p, src):
    """Largest gross input satisfying endpoint clearance alone, or None.

    This bound does not guarantee supported output or affordability.
    """
    if not p["ok"] or not _inside(p,p["sqrt"]):
        return None
    s, L = p["sqrt"], p["liquidity"]
    low = p["lower"] + (p["lower"] + PAD - 1)//PAD
    high = p["upper"] - (p["upper"] + PAD - 1)//PAD
    if src == p["t0"]:
        n = ((s-low)*L*Q - 1)//(s*low)
    else:
        _require(src == p["t1"], "source side")
        n = ((high-s)*L - 1)//Q
    return min((1<<64)-1, ((n+1)*PPM - 1)//(PPM-p["fee"]))


def _leg(p,src,dst,amount):
    if not p["ok"]:
        return None,"POOL"
    _require(_u(amount) and (src,dst) in ((p["t0"],p["t1"]),(p["t1"],p["t0"])),
             "amount or market")
    price, L = p["sqrt"], p["liquidity"]
    if not _inside(p,price):
        return None,"START"
    n = amount - (amount*p["fee"] + PPM - 1)//PPM
    if n == 0:
        return None,"ZERO_NET"
    if src == p["t0"]:
        den = L*Q + n*price
        end = (L*Q*price + den-1)//den
        out,limit = L*(price-end)//Q, p["usable1"]
    else:
        end = price + n*Q//L
        out,limit = L*Q*(end-price)//(price*end), p["usable0"]
    passed = _inside(p,end)
    _require(passed == (amount <= _guard_limit(p,src)), "guard disagreement")
    if not passed:
        return None,"END"
    if out < 1:
        return None,"DUST"
    if out > limit:
        return None,"VAULT"
    return out,"PRICED"


def _walk(frame,path,amount):
    if frame is None:
        return None,"PENDING"
    if not _has_bank(frame):
        return None,"NO_BANK"
    for src,dst in path:
        k = f"{src}-{dst}"
        if k not in POOLS:
            k = f"{dst}-{src}"
        amount,status = _leg(frame["pools"][k],src,dst,amount)
        if amount is None:
            return None,k+"/"+status
    return amount,"PRICED"


def _trade(a,b,path,amount):
    bought,why = _walk(a,path,amount)
    if bought is None:
        return dict(principal=amount,buy=None,immediate=None,sale=None,
                    reasons=(why,"NO_ENTRY","NO_ENTRY"))
    inverse = tuple((y,x) for x,y in reversed(path))
    unchanged,u = _walk(a,inverse,bought)
    if _time(a,b):
        sale,status = _walk(b,inverse,bought)
    else:
        sale,status = None,("PENDING" if b is None else "NO_BANK" if not _has_bank(b) else "TIME")
    _require(unchanged is None or unchanged < amount,"same-state excess")
    return dict(principal=amount,buy=bought,immediate=unchanged,sale=sale,
                reasons=(why,u,status))


def assess(frames):
    """Coverage only, even if handed all sixteen frames. No cap or return output."""
    _validate(frames)
    counts = dict(planned_frames=16, released_frames=len(frames),
                  pending_frames=16-len(frames), banked_frames=0,
                  scheduled_pairs=8, released_pairs=0, timing_valid_pairs=0,
                  usable_reference_frames=0, usable_pool_starts=0,
                  baseline_entries_due=0, baseline_exits_due=0,
                  baseline_entries_supported=0, baseline_static_supported=0,
                  baseline_sales_supported=0, direct_endpoint_excludes_minimum=0)
    for frame in frames.values():
        if _has_bank(frame):
            counts["banked_frames"] += 1
            counts["usable_reference_frames"] += int(_spot(frame) is not None)
            counts["usable_pool_starts"] += sum(
                int(p["ok"] and _inside(p,p["sqrt"])) for p in frame["pools"].values())
    for i in range(2,10):
        a,b = frames.get(f"{i}a"),frames.get(f"{i}b")
        if a is None:
            continue
        counts["baseline_entries_due"] += len(ROUTES)
        if b is not None:
            counts["released_pairs"] += 1
            counts["timing_valid_pairs"] += int(_time(a,b))
            counts["baseline_exits_due"] += len(ROUTES)
        if _has_bank(a):
            for token in TOKENS:
                p = a["pools"][token+"-USDC"]
                limit = _guard_limit(p,U)
                if limit is not None and limit < MINIMUM:
                    counts["direct_endpoint_excludes_minimum"] += 1
        for path in ROUTES.values():
            mark = _trade(a,b,path,BASE)
            counts["baseline_entries_supported"] += int(mark["buy"] is not None)
            counts["baseline_static_supported"] += int(mark["immediate"] is not None)
            counts["baseline_sales_supported"] += int(mark["sale"] is not None)
    return counts


def _cash(mark,h,spot_a,spot_b):
    deposit = None if spot_a is None else spot_a*h/1000
    first = None if spot_a is None else spot_a*CHARGE/1000
    second = None if spot_b is None else spot_b*CHARGE/1000
    sale = mark["sale"]
    net = None if sale is None or first is None or second is None else (
        sale-mark["principal"]-deposit-first-second)
    sign = None if net is None else ("positive" if net>0 else "negative" if net<0 else "even")
    return dict(trade=mark,deposit=deposit,entry_fee=first,exit_fee=second,
                net_change=net,sign=sign)


def _scenario(i,h,route,a,b,ref,opening,sa,sb):
    stake = opening["stake"] if opening else None
    original = _cash(ref,h,sa,sb)
    adjusted = None
    if stake is not None:
        _require(MINIMUM <= stake <= BASE and stake + sa*(h+CHARGE)/1000 <= CAP,
                 "invalid stake")
        replay = _trade(a,b,ROUTES[route],stake)
        if stake == BASE:
            _require(replay == ref,"identical stake changed output")
        adjusted = _cash(replay,h,sa,sb)
    if opening is None:
        state = "unknown"
    elif stake is None:
        state = "below_minimum"
    elif adjusted["trade"]["buy"] is None:
        state = "entry_unpriced"
    elif adjusted["trade"]["sale"] is None:
        state = "sale_unpriced"
    elif adjusted["net_change"] is None:
        state = "fee_mark_missing"
    else:
        state = adjusted["sign"]
    both = adjusted is not None and adjusted["net_change"] is not None and (
        original["net_change"] is not None)
    return dict(start=i,route=route,hypothesis=h,opening=opening,
                original_cap_breach=None if opening is None else not opening["original_fits"],
                original=original,adjusted=adjusted,state=state,
                paired_change=adjusted["net_change"]-original["net_change"] if both else None)


def _summary(rows):
    states = ("unknown","below_minimum","entry_unpriced","sale_unpriced",
              "fee_mark_missing","positive","even","negative")
    counts = Counter(r["state"] for r in rows)
    _require(sum(counts[k] for k in states)==len(rows),"unpartitioned outcome")
    s = {k:counts[k] for k in states}
    s["planned"] = len(rows)
    s["cost_eligible"] = len(rows)-s["unknown"]-s["below_minimum"]
    s["net_priced"] = s["positive"]+s["even"]+s["negative"]
    s["sales_priced"] = s["net_priced"]+s["fee_mark_missing"]
    s["original_breaches"] = sum(r["original_cap_breach"] is True for r in rows)
    s["original_cost_unknown"] = sum(r["original_cap_breach"] is None for r in rows)
    s["original_fits"] = len(rows)-s["original_breaches"]-s["original_cost_unknown"]
    for mask in ("both","original_only","adjusted_only","neither"):
        s[mask] = 0
    for r in rows:
        x = r["original"]["net_change"] is not None
        y = r["adjusted"] is not None and r["adjusted"]["net_change"] is not None
        mask = ("both" if x and y else "original_only" if x else
                "adjusted_only" if y else "neither")
        s[mask] += 1
    return s


def _exact(value):
    if type(value) is F:
        return {"numerator":value.numerator,"denominator":value.denominator}
    if type(value) is dict:
        return {str(k):_exact(v) for k,v in value.items()}
    if type(value) in (tuple,list):
        return [_exact(v) for v in value]
    return value


def _compare_original(expected, actual):
    """The external adapter supplies (buy, immediate, sale) per (start, route)."""
    if expected is None:
        return "not supplied"
    _require(type(expected) is dict and set(expected)==set(actual)
             and all(type(k) is tuple and type(k[0]) is int and type(k[1]) is str
                     for k in expected), "baseline roster")
    for key, row in expected.items():
        _require(type(row) in (tuple,list) and len(row)==3 and
                 all(q is None or _u(q) for q in row) and
                 tuple(row)==tuple(actual[key][k] for k in ("buy","immediate","sale")),
                 "baseline mismatch")
    return "48 checked"


def closed_report(frames,*,authorize,checked_depth=None):
    """Restricted analysis for a complete authorized release after 9b only.

    External caller verifies release identity, first-observation and authority
    for the exact frame set, plan and method. Output is JSON-ready, money in
    micro-USDC except spot and original thresholds in USDC per wrapped SOL.
    """
    coverage = assess(frames)
    _require(len(frames)==len(ORDER) and callable(authorize) and
             authorize(SEAL,METHOD,frames) is True, "final release not established")
    marks = {s:_spot(frames[s]) for s in ORDER}
    refs,rows,openings = {},[],[]
    for i in range(2,10):
        a,b = frames[f"{i}a"],frames[f"{i}b"]
        sa,sb = marks[a["slot"]],marks[b["slot"]]
        if not _time(a,b):
            sb = None
        for route,path in ROUTES.items():
            refs[i,route] = _trade(a,b,path,BASE)
        for h in HYPOTHESES:
            op = _open(sa,h) if sa is not None else None
            openings.append(dict(start=i,hypothesis=h,opening=op))
            for route in ROUTES:
                rows.append(_scenario(i,h,route,a,b,refs[i,route],op,sa,sb))
    _require(len(refs)==48 and len(openings)==24 and
             len({(r["start"],r["route"],r["hypothesis"]) for r in rows})==len(rows)==144,
             "result grid")
    verified = _compare_original(checked_depth,refs)
    groups = {}
    for h in HYPOTHESES:
        group = [r for r in rows if r["hypothesis"]==h]
        groups[h] = dict(counts=_summary(group),
            by_start={i:_summary([r for r in group if r["start"]==i]) for i in range(2,10)},
            by_route={k:_summary([r for r in group if r["route"]==k]) for k in ROUTES})
    # Sale-bank size checks are separate diagnostics and never feed an opening.
    hypothetical = {s:{h:_open(p,h) for h in HYPOTHESES} if p is not None else None
                    for s,p in marks.items()}
    stress = F(6129,100)
    return _exact(dict(method=METHOD,seal=SEAL,coverage=coverage,baseline_check=verified,
                       bank_references=marks,bank_capacity_diagnostic=hypothetical,
                       openings=openings,stress_reference=stress,
                       stress={h:_open(stress,h) for h in HYPOTHESES},groups=groups,rows=rows))

