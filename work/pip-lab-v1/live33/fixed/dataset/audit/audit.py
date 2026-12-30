"""Companion consistency check for one already closed anonymous window, no I/O."""
_LAYOUT = "ABBABAABABBA"
_CYCLE = frozenset(("position","screen_us","review_us","rows"))
_ROW = frozenset(("slot","coin","pool","amount","selected","preflight","started","attempt"))
_REQ = frozenset(("position","slot","kind","us","ns"))
_DETAIL = frozenset(("position","slot","measures"))
_EXTRA = frozenset(("dispatches","begin_ns","finish_ns","review_ns","entry_bps","sale_bps"))
_HEAD = frozenset(("method","bps","amount","event","reason"))
_PAIR = _HEAD | frozenset(("begin_us","buy_us","sale_us","finish_us","batch_us","pair_us",
                           "minimum","exact_lot","checks_ok","fresh_now"))
_LEG = frozenset(("amount","nominal","minimum","dispatch_us","dispatch_ns","receipt_us","receipt_ns"))
_FAIL = frozenset(("entry_refused","sale_refused","aborted","unsupported","invalid","expired","timeout"))


class _Problem(ValueError):
    """All messages are local constants."""


def _require(test, label):
    if not test:
        raise _Problem(label)


def _uint(n, low=0, high=2**64-1):
    return type(n) is int and low <= n <= high


def _record(obj, fields, label, extra=()):
    _require(type(obj) is dict and all(type(k) is str for k in obj)
             and fields <= obj.keys() <= fields.union(extra),label)


def _threshold(method, leg, bps, unknown):
    """Only the amount threshold identity. No mark or price decision."""
    nominal, minimum = leg["nominal"], leg["minimum"]
    _require(all(_uint(leg[k],1) for k in ("amount","nominal","minimum"))
             and minimum <= nominal,"quantity")
    if method == "build":
        _require(bps is None or _uint(bps,75,75),"returned_bps")
        _require(minimum == (nominal*9925+9999)//10000,"build_minimum")
    else:
        # The 74 bps request does not prove the returned tolerance. Check the
        # original strict one-unit envelope and independent 75 bps floor.
        _require(bps is None or _uint(bps,0,75),"returned_bps")
        if bps is None:
            unknown("order_tolerance")
        candidates = range(76) if bps is None else (bps,)
        _require(minimum*10000 >= nominal*9925 and any(
            abs(minimum*10000 - nominal*(10000-t)) < 10000 for t in candidates),"order_minimum")


def _detail_clocks(detail, calls, unknown, paired):
    marks = tuple(detail.get(k) for k in ("begin_ns","finish_ns","review_ns"))
    if paired and any(t is None for t in marks):
        unknown("unrounded_clock")
    _require(all(t is None or _uint(t) for t in marks),"tick_type")
    first, last, review = marks
    trace = [t for t in (first,*(c["ns"] for c in calls),last,review) if t is not None]
    _require(all(a<=b for a,b in zip(trace,trace[1:])),"tick_order")
    return marks


def _paired(row, cycle, detail, calls, marks, unknown):
    a = row["attempt"]
    m = detail["measures"]
    _record(m, frozenset(("entry","sale")),"measures")
    _require(len(calls)==2,"pair_requests")
    _require(all(_uint(a[k],1) for k in ("begin_us","buy_us","sale_us","finish_us","minimum",
                                           "batch_us","pair_us")),"pair_type")
    _require(a["reason"]=="observed" and a["exact_lot"] is True and
             type(a["checks_ok"]) is bool and type(a["fresh_now"]) is bool,"pair_flags")
    for side,request in zip(("entry","sale"),calls):
        leg=m[side]
        _record(leg,_LEG,"leg")
        _threshold(a["method"],leg,detail.get(side+"_bps"),unknown)
        for key in ("dispatch","receipt"):
            _require(_uint(leg[key+"_us"],1) and _uint(leg[key+"_ns"]),"leg_clock")
        _require(request["kind"]==side and request["us"]==leg["dispatch_us"] and
                 request["ns"]==leg["dispatch_ns"],"dispatch_binding")
    buy, sale = m["entry"], m["sale"]
    _require(buy["amount"]==row["amount"]==a["amount"] and sale["amount"]==buy["minimum"]
             and a["minimum"]==sale["minimum"],"lot")
    begin, end = a["begin_us"], a["finish_us"]
    t = buy["dispatch_us"]
    _require(a["buy_us"]==t and a["sale_us"]==sale["dispatch_us"],"projection_time")
    _require(cycle["screen_us"]<=begin<=t<=buy["receipt_us"]<=sale["dispatch_us"]
             <=sale["receipt_us"]<=end<=cycle["review_us"],"wall_order")
    first, last, review = marks
    e = buy["dispatch_ns"]
    _require(e<=buy["receipt_ns"]<=sale["dispatch_ns"]<=sale["receipt_ns"],"receipt_order")
    _require(end-begin<20_000_000 and end-t<=12_000_000 and
             2_100_000<=a["pair_us"]<=12_000_000 and
             a["pair_us"]<=a["batch_us"]<20_000_000 and
             a["pair_us"]<=cycle["review_us"]-t<=60_000_000,"wall_budget")
    # Even with no finish tick, floor(duration in microseconds) fixes a range
    # of only 1,000 possible integer instants for validation completion.
    lo = max(sale["receipt_ns"],e+a["pair_us"]*1000,a["batch_us"]*1000)
    hi = min(e+a["pair_us"]*1000+999,e+12_000_000_000,2**64-1)
    if first is not None:
        lo = max(lo,first+a["batch_us"]*1000)
        hi = min(hi,first+a["batch_us"]*1000+999,first+19_999_999_999)
    if review is not None:
        hi = min(hi,review)
        _require(0<=review-e<=60_000_000_000,"review_age")
    _require(lo<=hi and (last is None or lo<=last<=hi),"elapsed_binding")


def _requests(requests, cycles, stats):
    _require(type(requests) is list and len(requests)<=84,"request_count")
    grouped={}
    prices=set()
    previous=None
    for req in requests:
        _record(req,_REQ,"request_schema")
        pos, slot, kind = req["position"],req["slot"],req["kind"]
        _require(_uint(pos,1,12) and _uint(slot) and type(kind) is str and
                 kind in ("price","entry","sale"),"request_kind")
        _require(_uint(req["us"],1) and _uint(req["ns"]),"request_time")
        cycle=cycles[pos-1]
        _require(cycle["rows"] is not None and cycle["screen_us"]<=req["us"]<=cycle["review_us"],
                 "request_window")
        if previous is not None:
            _require(req["us"]-previous["us"]>=2_100_000 and
                     req["ns"]-previous["ns"]>=2_100_000_000,"global_spacing")
            _require(pos>=previous["position"],"position_order")
        if kind=="price":
            _require(slot==0 and req["us"]>cycle["screen_us"] and pos not in prices
                     and (previous is None or previous["position"]!=pos),
                     "price_order")
            prices.add(pos)
        else:
            _require(1<=slot<=len(cycle["rows"]),"request_slot")
            if previous is not None and previous["position"]==pos:
                _require(slot>=previous["slot"],"slot_order")
            group = grouped.setdefault((pos,slot),[])
            _require((not group and kind=="entry") or (len(group)==1 and kind=="sale"),"leg_order")
            group.append(req)
        stats[kind]+=1
        previous=req
    return grouped


def _row(row, cycle, detail, calls, assigned, unknown, stats):
    pos,slot=cycle["position"],row["slot"]
    _record(detail,_DETAIL,"detail_schema",_EXTRA)
    _require(_uint(detail["position"],pos,pos) and type(detail["slot"]) is type(slot)
             and detail["slot"]==slot,"detail_binding")
    attempt=row["attempt"]
    _require(attempt is None or type(attempt.get("event")) is str,"event")
    if assigned:
        _require(_uint(row["amount"],500000,1000000) and row["amount"]%10000==0,"assignment")
    if detail.get("dispatches") is not None:
        _require(_uint(detail["dispatches"],0,2) and detail["dispatches"]==len(calls),"dispatch_count")
    elif attempt is not None and attempt.get("event")!="pair":
        unknown("failure_dispatch_count")
    if attempt is None:
        _require(not calls and detail["measures"] is None,"unreported_request")
        _require(all(detail.get(k) is None for k in _EXTRA if k not in ("dispatches","review_ns")),
                 "unused_detail")
        if assigned:
            unknown("assigned_outcome")
        return
    _require(assigned,"unassigned_attempt")
    paired=attempt.get("event")=="pair"
    _record(attempt,_PAIR if paired else _HEAD,"attempt_schema")
    method,bps=("order",74) if _LAYOUT[pos-1]=="A" else ("build",75)
    _require(type(attempt["method"]) is str and attempt["method"]==method and
             _uint(attempt["bps"],bps,bps) and _uint(attempt["amount"],500000,1000000) and
             attempt["amount"]==row["amount"] and row["amount"]%10000==0,"assignment")
    tag=attempt["reason"]
    _require(type(tag) is str and 1<=len(tag)<=48 and "a"<=tag[0]<="z" and
             all("a"<=ch<="z" or "0"<=ch<="9" or ch=="_" for ch in tag),"reason")
    marks=_detail_clocks(detail,calls,unknown,paired)
    if paired:
        _paired(row,cycle,detail,calls,marks,unknown)
        stats["pairs"]+=1
        return
    _require(type(attempt["event"]) is str and attempt["event"] in _FAIL
             and detail["measures"] is None,"failure_shape")
    _require(not (attempt["event"]=="entry_refused" and (len(calls)>1 or tag.startswith("exit_")))
             and not (attempt["event"]=="sale_refused" and (not calls or tag.startswith("entry_"))),
             "failure_stage")
    for i,key in enumerate(("entry_bps","sale_bps")):
        value=detail.get(key)
        if value is not None:
            _require(i<len(calls) and _uint(value,75 if method=="build" else 0,75),"failed_tolerance")
    if tag in ("split_refused","entry_split_refused","exit_split_refused") or tag.startswith(
            ("entry_candidate_","entry_bridge_","exit_candidate_","exit_bridge_")):
        _require(calls and (attempt["event"]!="sale_refused" or len(calls)==2)
                 and not (tag.startswith("entry_") and len(calls)!=1) and
                 not (tag.startswith("exit_") and len(calls)!=2),"failure_reason")
    stats["failures"]+=1


def check(cycles, details, requests):
    """No scoring. 'ok' means no detected contradiction, 'complete' also requires no gaps."""
    counts={"price":0,"entry":0,"sale":0,"pairs":0,"failures":0,"rows":0}
    errors=[]
    missing={}
    def unknown(code):
        missing[code]=missing.get(code,0)+1
    try:
        _require(type(cycles) is list and len(cycles)==12 and type(details) is list,"layout")
        prev=0
        for pos,cycle in enumerate(cycles,1):
            _record(cycle,_CYCLE,"cycle_schema")
            _require(_uint(cycle["position"],pos,pos),"position")
            rows,start,review=cycle["rows"],cycle["screen_us"],cycle["review_us"]
            if rows is None:
                _require(start is None and review is None,"missing_cycle")
                continue
            _require(type(rows) is list and _uint(start,prev+1,2**63-1)
                     and _uint(review,start,2**63-1),"cycle_clock")
            prev=start
        groups=_requests(requests,cycles,counts)
        index=0
        closed=False
        seen=set()
        for cycle in cycles:
            if cycle["rows"] is None:
                closed=True
                unknown("missing_cycle")
                continue
            selected=0
            review_tick=None
            for slot,row in enumerate(cycle["rows"],1):
                _record(row,_ROW,"row_schema")
                _require((row["slot"] is None or _uint(row["slot"],slot,slot)) and
                         (row["coin"] is None or _uint(row["coin"],1)) and
                         _uint(row["pool"],1) and _uint(row["amount"],1) and
                         type(row["selected"]) is bool and type(row["started"]) is bool and
                         (row["preflight"] is None or type(row["preflight"]) is bool) and
                         (row["attempt"] is None or type(row["attempt"]) is dict),"row_type")
                selected+=int(row["selected"])
                _require(selected<=3,"selection_count")
                if row["slot"] is None or row["coin"] is None:
                    closed=True
                    unknown("unresolved_row")
                assigned=(not closed and row["coin"] not in seen and row["selected"] and
                          row["preflight"] is True and not row["started"])
                seen.add(row["coin"])
                _require(index<len(details),"missing_detail")
                calls=groups.pop((cycle["position"],slot),[])
                _row(row,cycle,details[index],calls,assigned,unknown,counts)
                t=details[index].get("review_ns")
                if t is not None:
                    _require(_uint(t) and (review_tick is None or review_tick==t),"review_binding")
                    review_tick=t
                counts["rows"]+=1
                index+=1
        _require(not groups and index==len(details),"extra_detail")
    except _Problem as exc:
        errors.append(exc.args[0])
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,ArithmeticError):
        errors.append("invalid_input")
    return dict(ok=not errors,complete=not errors and not missing,errors=errors,
                unknown=sorted(missing),unknown_counts=missing,counts=counts if not errors else None)
