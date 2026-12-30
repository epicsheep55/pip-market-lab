"""Audit just the four released summaries. No capture or live data access."""
from collections import Counter
from csv import DictReader
from decimal import Decimal as D
from hashlib import sha256
from io import StringIO
from itertools import combinations
import json
from pathlib import Path

DIR = Path(__file__).resolve().parents[1] / "architecture" / "handoffs"
HASHES = {
    "tick-01.json": "827184ce52d143769f56f0e04abe10087c827cf9c7cd6681ff9c86bf25d77a03",
    "flags-01.csv": "68017b41431972cf586967c7134fbf3c941176a63f7af4f4c5e4e211310c0ab3",
    "public-05.json": "6dec3bf4969940b80a23119260801964bd582dc2609bbc9e3dd4e0f052f738ed",
    "floors-05.json": "1c0473e10111abd1931e49b4b3e01e80793a470b548932163b6afc6251b82a03"
}

def release(name):
    raw = (DIR / name).read_bytes()
    if sha256(raw).hexdigest() != HASHES[name]:
        raise ValueError("release changed: " + name)
    if name.endswith(".csv"):
        return list(DictReader(StringIO(raw.decode('utf-8-sig'))))
    return json.loads(raw, parse_float=D)

def net(ask,bid):
    return D('99.8') * D(bid) / D(ask) - 100

def report():
    tick, rows, panel, floors = (release(name) for name in HASHES)
    assert tick["slots"] == tick["scheduled"] == tick["received"] == 1
    assert tick["source"] not in panel["sources"] and panel["sources"] == floors["sources"]
    assert len({r["decision_utc"] for r in rows}) == 1
    keys = list(rows[0])
    roles = keys[keys.index("MARKET_RISK"):]
    assert len(roles) == 12
    assert {r["base"] for r in rows} == {"TAO","UNI"} and len(rows) == 2
    voters = [x for x in roles if len({r[x] for r in rows}) > 1]
    assert voters == ['CHANGE_5M']
    counts = Counter()
    pivotal = {}
    for r in rows:
        assert set(r[x] for x in roles) == {"YES","NO"}
        yes = {x for x in roles if r[x] == "YES"}
        assert set(roles[:2]) <= yes and len(yes) == int(r["yes"])
        assert r["flag"] == "YES" and r["book_sides"] == "1"
        assert all(r[d] == "neither" for d in ["last_only","with_daily","status"])
        assert all(int(r[d + "_yes_" + e]) == len(yes)
                   for d in ["up","down"] for e in ["min","max"])
        assert abs(net(r["ask"],r["later_bid"])-D(r["net_pct"])) < D("1e-11")
        counts[len(yes)] += 1
        pivotal[r["base"]] = [sum(len(yes)-k < 10 or bool(set(roles[:2]) & set(reverse))
                                   for reverse in combinations(yes,k)) for k in [1,2]]
    for n in range(9,13):
        agg=tick["by_class"]["nines" if n==9 else "yes"+str(n)]
        assert agg["total"] == agg["resolved"] == counts[n] and not agg["changed"]
    assert tick["by_class"]["flags"]["any_vote_change_max"] == 0
    assert pivotal == {"TAO":[2,55],"UNI":[10,45]}
    (a,) = tick["timing_rows"]
    assert a["symbol"] == "TAOUSDT" and a["yes"] == 11
    assert a["ask"] == a["delay"]["value"] and a["decision"] > a["at"]
    for name,target in [("delay",60),("sale",900)]:
        leg = a[name]
        target += a["decision"]
        assert target <= leg["at"] <= target+90
        assert leg["at"] <= leg["receipt"] <= target+120
    assert a["delay"]["at"]-a["at"] == D("90.204")
    assert a["sale"]["at"] - a["delay"]["at"] == D("879.455")
    assert net(a["ask"],a["sale"]["value"]) == net(a["delay"]["value"],a["sale"]["value"])
    r = panel["records"]
    k = lambda x:(x["slot"],x["category"],x["asset"],x["quote"])
    selected = [x for x in r if x["comparison"]=="cash"]
    scored = [x for x in r if x["comparison"] in ("score10","score11","score12")]
    assert len(selected)==len(scored)==len({k(x) for x in selected})==17
    assert {k(x) for x in selected} == {k(x) for x in scored}
    assert len({k(x)[:2] for x in selected})==17
    assert len(r)==115 and panel["starts"]==5 and floors["flagged"]["obs"]==18
    assert floors["voting"]["obs"]==1615
    support={}
    for n in [10,11,12]:
        target=[x for x in r if x["comparison"]==str(n)+"vs9"]
        assert {k(x) for x in target}=={k(x) for x in scored if x["yes"]==n}
        pairs=[x for x in target if x["status"]=="priced"]
        assert all(x["status"] in {"priced","no_peer"} for x in target)
        support[n]=[len(target),len(pairs),len({x["slot"] for x in pairs})]
    assert support=={10:[12,3,2],11:[4,1,1],12:[1,0,0]}
    assert sum(v*v for v in Counter(x["asset"] for x in selected).values())==51
    assert sum(sum(z.values()) for z in tick["precision"].values())==272
    assert (tick["rows"],tick["complete"],tick["vetoed"])==(319,289,255)
    return dict(tick_flags_by_yes=dict(counts),hypothetical_one_two_pivotal=pivotal,
                tick_any_changes=0,panel_selected_paired_starts=support,
                complete_clear_bounds=[max(0,289-255),min(289,319-255)])
if __name__=="__main__":
    print(json.dumps(report(), sort_keys=True, indent=2))
