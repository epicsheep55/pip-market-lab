"""Standalone denominator controls. Invented upstream labels, no real data or collector."""
from collections import Counter
from copy import deepcopy
from itertools import product
import json


NAMES = tuple("SIM"+chr(65+i//26)+chr(65+i%26) for i in range(28))
FEEDS = ("iex","sip")
SLOTS = tuple(product(NAMES, FEEDS))
QUOTED = ("rejected","wide","tight")
ACCEPTED = ("wide","tight")
ALL = ("unattempted","unreturned","missing","unrecognized",*QUOTED)


def require(condition):
    if not condition:
        raise ValueError("inconsistent synthetic packet")


def packet(labels, failed=False, requested=False):
    """A returned row has a list of zero, one or two invented upstream labels."""
    rows = []
    for (sym, feed), label in zip(SLOTS, labels, strict=False):
        observed = label in QUOTED
        rows.append(dict(symbol=sym,feed=feed,status="present" if observed else label,
                         data=[label] if observed else []))
    return dict(symbols=list(NAMES), rows=rows, queries=len(rows)+int(failed),
                coverage="requested" if requested else "partial")


def audit(sample):
    require(type(sample) is dict and sample.get("symbols")==list(NAMES))
    rows, n, flag = sample.get("rows"), sample.get("queries"), sample.get("coverage")
    require(type(rows) is list and type(n) is int and len(rows)<=n<=56 and n-len(rows)<=1)
    require(flag in ("partial","requested"))
    require(flag!="requested" or len(rows)==56)
    state = dict.fromkeys(SLOTS, "unattempted")
    for i, row in enumerate(rows):
        require(type(row) is dict)
        slot = row.get("symbol"),row.get("feed")
        require(slot==SLOTS[i])
        data, tag = row.get("data"),row.get("status")
        require(type(data) is list and len(data)<=2)
        if tag=="present":
            require(data and all(q in QUOTED for q in data))
            state[slot] = data[0]
        else:
            require(tag in ("missing","unrecognized") and not data)
            if tag=="unrecognized":
                require(flag=="partial" and i+1==n==len(rows))
            state[slot] = tag
    if n!=len(rows):
        state[SLOTS[n-1]]="unreturned"
    feed_counts = {f:dict(Counter(state[s,f] for s in NAMES)) for f in FEEDS}
    for f in FEEDS:
        assert sum(feed_counts[f].values())==28 and set(feed_counts[f])<=set(ALL)
    pairs = [(state[s,"iex"],state[s,"sip"]) for s in NAMES]
    quoted = sum(a in QUOTED and b in QUOTED for a,b in pairs)
    comparable = [(a,b) for a,b in pairs if a in ACCEPTED and b in ACCEPTED]
    common = sum(a==b=="tight" for a,b in comparable)
    differential = sum(a!=b for a,b in comparable)
    assert 0<=common<=len(comparable)<=quoted<=28
    return dict(attempted=n,returned=len(rows),unreturned=n-len(rows),unattempted=56-n,
                slots=56,symbols=28,feeds=feed_counts,raw_pairs=quoted,comparable=len(comparable),
                both_tight=common,opposite_spread_decisions=differential,
                comparable_tight_fraction=[common,len(comparable)] if comparable else None)


def check():
    prefixes = 0
    for n in range(57):
        for failed in ([False,True] if n<56 else [False]):
            r = audit(packet(["tight"]*n,failed=failed))
            assert r["symbols"]==28 and r["slots"]==56
            assert r["attempted"]==n+int(failed) and r["unreturned"]==int(failed)
            assert r["unattempted"]==56-n-int(failed)
            assert r["both_tight"]==r["comparable"]==r["raw_pairs"]==n//2
            assert r["feeds"]["iex"].get("tight",0)==(n+1)//2
            assert r["feeds"]["sip"].get("tight",0)==n//2
            prefixes+=1
    for n in range(56):
        r = audit(packet(["tight"]*n+["unrecognized"]))
        assert r["attempted"]==r["returned"]==n+1
        assert r["unreturned"]==0 and r["unattempted"]==55-n
        assert r["feeds"][FEEDS[n%2]]["unrecognized"]==1 and r["comparable"]==n//2
    empty = audit(packet(["missing"]*56,requested=True))
    assert empty["returned"]==56 and empty["raw_pairs"]==0
    assert empty["comparable_tight_fraction"] is None
    overlap = audit(packet(["tight","tight"]*14+["missing","missing"]*14,requested=True))
    split = audit(packet(["tight","missing"]*14+["missing","tight"]*14,requested=True))
    assert overlap["feeds"]==split["feeds"] and overlap["both_tight"]==14
    assert split["raw_pairs"]==split["opposite_spread_decisions"]==0
    complete = audit(packet(["tight","wide"]*14+["wide","tight"]*14,requested=True))
    assert complete["comparable"]==complete["opposite_spread_decisions"]==28
    assert complete["both_tight"]==0
    pairs = 0
    for a,b in product(("missing",*QUOTED),repeat=2):
        q = packet([a,b])
        for row in q["rows"]:
            if row["data"]:
                row["data"].append("tight")
        observed = audit(q)
        assert observed["raw_pairs"]==int("missing" not in (a,b))
        assert observed["comparable"]==int({a,b}<={"wide","tight"})
        assert observed["both_tight"]==int((a,b)==("tight","tight"))
        assert observed["opposite_spread_decisions"]==int({a,b}=={"wide","tight"})
        pairs+=1
    good = packet(["tight"]*56,requested=True)
    invalid = [dict(good, queries=q) for q in (-1,55,56.0,57)]
    invalid += [dict(packet([]),queries=True),dict(packet([]),queries=2),packet([],requested=True),
                packet(["unrecognized","tight"]),packet(["missing"]*55+["unrecognized"],requested=True),
                dict(good,symbols=list(NAMES[:-1])+[NAMES[0]]),
                dict(good,symbols=list(reversed(NAMES))),dict(good,rows=good["rows"][1:])]
    for i,changes in ((1,{"feed":"iex"}),(2,{"symbol":NAMES[0]}),(1,{"symbol":"UNKNOWN"}),
                      (2,{"feed":"other"}),(0,{"data":[]}), (0,{"status":"missing"}),
                      (0,{"data":["tight"]*3}), (0,{"status":"unexpected"})):
        bad=deepcopy(good)
        bad["rows"][i].update(changes)
        invalid.append(bad)
    for bad in invalid:
        try:
            audit(bad)
        except ValueError:
            continue
        raise AssertionError("invalid packet admitted")
    return dict(research_only=True,orders=0,checks=prefixes+56+4+pairs+len(invalid),
                prefix_cases=prefixes,terminal_unrecognized=56,paired_statuses=pairs,
                full_controls=4,malformed_refusals=len(invalid),expected_symbols=28,expected_slots=56,
                full_return_without_any_pair=empty["returned"],tight_per_feed=14,
                comparable_at_same_margins=[split["comparable"],overlap["comparable"]],
                real_packets=0)


if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True,allow_nan=False))
