"""One independent projection per case. The caller supplies both sealed visits."""
from itertools import product
from pathlib import Path
import runpy


HERE = Path(__file__).resolve().parent
M = runpy.run_path(str(HERE / "oracle.py"))


def _usd(cents):
    if cents is None:
        return None
    return ("-" if cents < 0 else "") + f"{abs(cents)//100}.{abs(cents)%100:02d}"


def _asset(steps, scale):
    digits = len(str(scale))-1
    return f"{steps//scale}.{steps%scale:0{digits}d}"


def _record(batch, market, visit):
    if not batch:
        return None
    try:
        if (batch["status"]!="complete" or batch["visit"]!=visit or batch["venue"]!="Bitstamp"
            or batch["research_only"] is not True or type(batch["orders"]) is not int or batch["orders"]!=0):
            return None
        if [item["market"] for item in batch["books"]] != list(M["SCALE"]):
            return None
        start,end = {"First":(1798651140,1798651200),"Second":(1798652100,1798652340)}[visit]
        begin,finish = batch["started_ns"],batch["finished_ns"]
        if not start*10**9 <= begin < finish < end*10**9:
            return None
        prior = begin
        for item in batch["books"]:
            r = item["receipt"]
            if not prior <= r["start_ns"] <= r["seen_ns"] <= finish:
                return None
            prior = r["seen_ns"]
        book, = [item for item in batch["books"] if item["market"]==market]
        point = book["point"]
        rule = batch["rules"][market]
        receipt = book["receipt"]
        symbol = market.replace("-","").lower()
        ident = (symbol,market[:3],"USD",market.replace("-","/"),"SPOT")
        if tuple(rule[k] for k in ("market_symbol","base_currency","counter_currency","name","market_type"))!=ident:
            return None
        if any(rule[k]!="Enabled" for k in ("matching","trading","instant_and_market_orders")):
            return None
        if M["number"](rule["minimum_order_value"])!=10:
            return None
        if rule["base_decimals"]!={"BTC-USD":8,"ETH-USD":6,"SOL-USD":5}[market]:
            return None
        if rule["counter_decimals"]!={"BTC-USD":2,"ETH-USD":2,"SOL-USD":3}[market]:
            return None
        if any(rule.get(k) is not None for k in
               ("maximum_order_amount","maximum_order_value","minimum_order_amount","tick_size")):
            return None
        if (point["market"]!=market or receipt["status"]!=200 or
            receipt["path"]!="/api/v2/order_book/"+symbol+"/"):
            return None
        bid,ask,_,_ = (M["number"](point[k]) for k in ("bid","ask","bid_size","ask_size"))
        if bid>=ask:
            return None
        for p,s in ([[point["bid"],point["bid_size"]],[point["ask"],point["ask_size"]]]
                    + (book["bids"] if visit=="Second" else [])):
            if (M["number"](p)*10**rule["counter_decimals"])%1 or (M["number"](s)*10**rule["base_decimals"])%1:
                return None
        source, seen = book["source_us"], receipt["seen_ns"]
        clock = (source, seen, book["source_seconds"], book["age_ns"], point["seen_ms"], point["source_ms"])
        if any(type(t) is not int for t in clock) or source<=0 or seen<=0:
            return None
        if (source//10**6!=book["source_seconds"] or seen-source*1000!=book["age_ns"]
            or not 0<=book["age_ns"]<=15_000_000_000 or seen//10**6!=point["seen_ms"]
            or source//1000!=point["source_ms"]):
            return None
        return book
    except (KeyError, TypeError, ValueError, IndexError):
        return None


def _bids(one, two):
    if one is None or two is None:
        return None
    try:
        if not M["clock_ok"](one["source_us"],one["receipt"]["seen_ns"],
                             two["source_us"],two["receipt"]["seen_ns"]):
            return None
        rows = two["bids"]
        if type(rows) is not list or not 1 <= len(rows) <= 32:
            return None
        if rows[0] != [two["point"]["bid"],two["point"]["bid_size"]]:
            return None
        levels = M["_levels"](rows)
        if levels[-1][0]*100 < levels[0][0]*99:
            return None
        maximum = M["buy"](one["point"],40000,100,60)
        declared = two["stop_reason"]
        excluded = two["first_excluded_price"]
        # coverage takes priority over the 32-row cap at equality.
        available = [int(size*maximum.scale) for _,size in levels]
        if len(rows)>2 and sum(available[:-1])>=maximum.units:
            return None
        if len(rows)>=2 and sum(available)>=maximum.units:
            reason = "coverage"
        elif len(rows)==32:
            reason = "depth_limit"
        elif excluded is not None:
            if M["number"](excluded)*100>=levels[0][0]*99:
                return None
            reason = "impact_limit"
        else:
            reason = "provided_end"
        if reason!=declared or (reason!="impact_limit" and excluded is not None):
            return None
        return rows
    except (KeyError, TypeError, ValueError, IndexError):
        return None


def predict(first, second=None):
    outcomes = {}
    for market in M["SCALE"]:
        one = _record(first,market,"First")
        two = _record(second,market,"Second")
        if one and two and first["rules"][market]!=second["rules"][market]:
            two = None
        bids = _bids(one,two)
        for capital,pct,fee in product((8,40000),(10,100),(60,120)):
            entry = (M["buy"](one["point"],capital,pct,fee) if one else
                     M["Entry"](M["SCALE"][market],0,0,0,fee))
            for mode in ("top","depth"):
                exit_ = M["sell"](entry,bids,top_only=mode=="top")
                if not entry.units:
                    status = "no_entry"
                elif not exit_.units:
                    status = "open"
                else:
                    status = "partial" if exit_.left else "closed"
                assert exit_.units+exit_.left==entry.units
                outcomes[capital,pct,fee,market,mode] = dict(
                    status=status, quantity=_asset(entry.units,entry.scale),
                    sold=_asset(exit_.units,entry.scale), residual=_asset(exit_.left,entry.scale),
                    entry_cost=_usd(entry.debit_cents) if entry.units else None,
                    proceeds=_usd(exit_.credit_cents) if exit_.units else None,
                    pnl=_usd(exit_.pnl_cents))
    assert len(outcomes)==48
    return outcomes
