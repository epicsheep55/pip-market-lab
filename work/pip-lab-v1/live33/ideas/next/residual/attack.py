"""Synthetic D=0 prefix challenge. Accept the driver as a callable, never a data source."""
from copy import deepcopy
from decimal import Decimal as D

FEEDS = ("kucoin","binance")
NAMES = ("BNB","BTC","ETH","SOL","TAO","XRP","ZEC")
ARMS = tuple((f,m) for f in FEEDS for m in (0,200))
ZERO = D(0)


def frame(t, opening=100, loss=(), fault=None):
    """Only BTC rises in the broad decline. Four other coins finish above the daily start."""
    end = (t+1)*3600
    rows = []
    for f in FEEDS:
        for s in NAMES:
            x = 100
            if -24 <= t <= -2:
                x = 101 if s=="BTC" else 99
            elif t==-1 and s in ("BNB","ETH","SOL","TAO"):
                x = 101
            elif t==1 and s=="BTC" and f=="kucoin":
                x = opening
            elif t==2 and s=="BTC":
                x = 150
            low = 80 if s=="BTC" and f in loss else x
            row = dict(feed=f,symbol=s,hour=t,publication=end,receipt=end+1800,
                       revision=0,final=True,open=D(x),low=D(low),close=D(x))
            if fault=="no_binance" and f=="binance":
                continue
            if fault=="missing_btc" and (f,s)==("binance","BTC"):
                continue
            if fault=="expired_btc" and (f,s)==("binance","BTC"):
                row["receipt"] += 1
            if fault=="bad_kucoin" and (f,s)==("kucoin","BTC"):
                row["revision"] = 1
            rows.append(row)
    return tuple(rows)


def prefix(extra, incomplete):
    for t in range(-168,1):
        yield frame(t)
    yield from extra
    if incomplete:
        raise AssertionError("Driver read past an incomplete frame")


def same_or_absent(x):
    return x is None or (type(x) is D and x==0)


def check_case(challenge, name, extra, expected, incomplete=False):
    """A receipt may fail globally while individual observable settlements still bind."""
    answer = deepcopy(challenge(prefix(extra,incomplete),synthetic=True))
    assert answer["withheld"] is True and answer["result"] is None and answer["causes"], name
    assert type(answer["at_hour"]) is int
    if incomplete:
        assert answer["at_hour"]==len(extra), name
    assert len(answer["reviews"])==1, name
    decision = answer["reviews"][0]
    assert type(decision["d"]) is int and decision["d"]==0
    assert type(decision["known_by"]) is int and decision["known_by"]==1800
    assert decision["kucoin"]==decision["binance"]==("BTC",24)
    assert decision["prior_ok"]==(True,)*4
    assert len(answer["records"])==4 and set(answer["retained_cash"])==set(ARMS)
    legs = {(r["feed"],r["micro"]):r for r in answer["records"]}
    assert set(legs)==set(ARMS)
    outstanding,held,pending = ZERO,set(),set()
    for key in ARMS:
        leg = legs[key]
        assert type(leg["micro"]) is int and type(leg["d"]) is int and leg["d"]==0
        assert leg["symbol"]=="BTC" and leg["hours"]==24
        state = expected[key[0]]
        assert leg["status"]==state, (name,key,state,leg["status"])
        cash = answer["retained_cash"][key]
        assert type(cash) is D
        if state=="pending":
            assert cash==8 and same_or_absent(leg["debit"])
            assert same_or_absent(leg["credit"]) and same_or_absent(leg["net"])
            assert leg["exit"] is None
            pending.add(key)
            continue
        assert type(leg["entry"]) is int and leg["entry"]==1
        assert type(leg["debit"]) is D and D(".42") <= leg["debit"] <= D(".62")
        if state=="held":
            assert leg["exit"] is None and same_or_absent(leg["credit"]) and same_or_absent(leg["net"])
            assert cash==8-leg["debit"], (name,key,"unsettled credit")
            held.add(key)
            outstanding += leg["debit"]
        else:
            assert state=="sold" and type(leg["exit"]) is int
            assert leg["exit"]==(1 if key[0]=="kucoin" else 2)
            assert type(leg["credit"]) is D and 0 < leg["credit"] < leg["debit"]
            assert leg["net"]==leg["credit"]-leg["debit"] < 0
            assert cash==8+leg["net"] < 8, (name,key,"missing loss")
    assert type(answer["outstanding"]) is D and answer["outstanding"]==outstanding, name
    assert held <= set(answer["unresolved"]) <= held|pending, (name,answer["unresolved"])
    receipt = dict(at_hour=answer["at_hour"],states=list(expected.values()),
                   outstanding=str(outstanding),losses=sum(v["status"]=="sold" for v in legs.values()))
    return decision,legs,receipt


def audit(challenge):
    pending,held,sold = "pending","held","sold"
    cases = (
        ("before_open",(),(pending,pending),False),
        ("entry",(frame(1),),(held,held),False),
        ("other_open",(frame(1,opening=90),),(held,held),False),
        ("higher_mark",(frame(1),frame(2)),(held,held),False),
        ("missing_entry",(frame(1,fault="no_binance"),),(held,pending),True),
        ("first_loss",(frame(1,loss=("kucoin",)),),(sold,held),False),
        ("missing_after_loss",(frame(1,loss=("kucoin",)),frame(2,fault="missing_btc")),(sold,held),True),
        ("late_after_loss",(frame(1,loss=("kucoin",)),frame(2,fault="expired_btc")),(sold,held),True),
        ("valid_peer_sale",(frame(1,loss=("kucoin",)),
                            frame(2,loss=("binance",),fault="bad_kucoin")),(sold,sold),True),
    )
    facts,legs = {},{}
    sealed = None
    for name,extra,states,bad in cases:
        expected = dict(zip(FEEDS,states,strict=True))
        review,legs[name],facts[name] = check_case(challenge,name,extra,expected,bad)
        if sealed is None:
            sealed = review
        assert review==sealed, (name,"D=0 review changed")
    for arm in ARMS:
        original = legs["entry"][arm]
        changed = legs["other_open"][arm]
        assert (changed["debit"]!=original["debit"]) == (arm[0]=="kucoin"), arm
        assert legs["higher_mark"][arm]["debit"]==original["debit"]
        if arm[0]=="kucoin":
            assert legs["missing_entry"][arm]["debit"]==original["debit"]
        for scenario in ("missing_after_loss","late_after_loss","valid_peer_sale"):
            for field in ("debit","entry","status","exit","credit","net"):
                if arm[0]=="binance" and scenario=="valid_peer_sale" and field not in ("debit","entry"):
                    continue
                assert legs[scenario][arm][field]==legs["first_loss"][arm][field], (scenario,arm,field)
    return dict(only_synthetic=True,choice=["BTC",24],known_by=1800,
                checked_prefixes=len(facts),all_withheld=True,records=facts)
