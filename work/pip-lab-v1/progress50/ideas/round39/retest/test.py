"""Invented clocks, prices, sizes and gaps. No price archive loads."""
from pathlib import Path
from types import SimpleNamespace
import runpy
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from primary import D, CAP, BASE, add, expand, term, key

prev = runpy.run_path(str(BASE/"primary.py"))
r31, _, r27 = prev["utilities"]()
clock = dict(FEEDS=["a","b"], FEES=[0,200], NAMES=list("ABCDEFG"), H=1,
             START={"restart":24}, END=61, stamp=str)
grid = {"a":{0:"A", 6:"B", 12:"", 24:"C", 35:"A", 36:"D"},
        "b":{0:"D", 6:"", 24:"C", 36:"B"}}
rows = [dict(feed=f,decision=str(t),symbol=s,restart=str(int(t>=24)))
        for f, seq in grid.items() for t,s in seq.items() if s and t<36]
tasks, chosen, suffix, late = expand(clock, grid, rows)
assert len(tasks)==84 and len(chosen)==12 and len(suffix)==3 and late=={"a":1,"b":1}
assert ("a",200,"35","A") in chosen and ("b",0,"0","A") not in chosen
assert ("a",0,"6","C") in tasks and ("a",200,"6","C") in tasks
assert not any(k[2]=="36" for k in tasks)
for bad in (rows[:-1], rows+rows[:1], [dict(rows[0],symbol="B")]+rows[1:],
            [dict(rows[0],restart="1")]+rows[1:]):
    try:
        expand(clock,grid,bad)
    except AssertionError:
        continue
    raise AssertionError("accepted incorrect schedule")
print("PASS six clock pairs expanded to 84 unique terms, exact horizon, overlaps, suffix and bad schedules")


class Absent(Exception):
    def __init__(self,t,debit):
        self.t, self.debit, self.what = t, debit, "fixture"


calls = []
def synthetic(book, rule, lot, cash, cache):
    assert cash==D(8) and lot not in cache and book[lot[3]] == "synthetic"
    calls.append(lot)
    f,m,d,s = lot
    if s in ("E","F"):
        raise Absent(10,D(".60") if s=="F" else D(0))
    if s=="D":
        state, rec = "close", None
    else:
        q = D(".61")
        debit = q*D("1.001") + D(m)/1000000
        credit = q*D(".999") - D(m)/1000000
        rec = str(int(d)+1),str(int(d)+25),"time",q,D(1),D(1),debit,credit,credit-debit,D(0)
        state = "ok"
    cache[lot] = (state,rec,"shared_day")
    return state,rec,"computed"


v = SimpleNamespace(terms=lambda cash:min(CAP,cash/10),epoch=int,iso=str,FEE=D(".001"),
                    STOP=D(".85"),bounds=lambda *args:None,ticked=lambda p,*args:p)
c = SimpleNamespace(v=v,H=1,DAY=24,U=61,Absent=Absent,SOLD=r31["LOT_FIELDS"],initial=synthetic,
                    TICKET=CAP,integrity=lambda *args:None)
days = r27["Days"](c,{s:SimpleNamespace(step=D(".01"),tick=D(".01")) for s in "ABCDEFG"})
loaded, problems = [], []
book = prev["LazyBook"]("a",lambda feed:loaded.append(feed) or {s:"synthetic" for s in "ABCDEFG"})
for s,state in (("A","close"),("B","open")):
    lot = "a",0,"0",s
    assert add(days.cache,lot,state,None,"archived")
    assert not add(days.cache,lot,state,None,"duplicate")
    row = term(c,days,book,lot,problems)
    assert key(row)==lot and row["status"]==state and row["origin"]=="archived"
    assert all(row[f]=="" for f in c.SOLD)
try:
    add(days.cache,lot,"close",None,"conflict")
except AssertionError:
    pass
else:
    raise AssertionError("accepted a conflicting record")
assert not loaded and not calls
fresh = [term(c,days,book,lot,problems)
         for lot in (("a",200,"0","A"),("a",0,"0","C"),("a",0,"6","C"),
                     ("a",200,"0","D"),("a",200,"0","E"),("a",200,"0","F"))]
assert len(calls)==len(days.new)==6 and loaded==["a"]
assert [r["status"] for r in fresh]==["ok","ok","ok","close","missing","unresolved"]
assert fresh[0]["debit"]-fresh[1]["debit"]==D(".0002")
assert fresh[1]["credit"]-fresh[0]["credit"]==D(".0002")
assert int(fresh[1]["exit"])>int(fresh[2]["entry"])
assert all(r["origin"]=="new" for r in fresh)
assert len(problems)==2 and [r["debit"] for r in problems]==[0,D(".60")]
assert fresh[-1]["debit"]==D(".60") and fresh[-2]["debit"]==""
assert all(not r["net"] and not r["credit"] for r in fresh[-3:])
print("PASS fixed independent cash, overlapping terms, both fees, refusal reuse, conflicting duplicates, missing and unresolved")
