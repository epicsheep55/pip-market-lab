"""The R1 decision clock, two archives, one USDC-only account implementation."""
import csv
from collections import Counter
import gzip
from hashlib import sha256
import io
import json
import math
import sys

from inputs import D, ENG, MOOD, PINS, COINS, check, need, pinned, read, sha
import bars

PIN = "c025b80da6c98cbfe4fe24aca0c9ccf890e62ff65b6c1dba593f5f4813be4605"
pinned()
sys.path.insert(0, str(ENG))
import rules
import features
import sim
import tape
for lib in (rules, features, sim, tape):
    need(lib.__file__ == str(ENG / (lib.__name__+".py")), "wrong code import")

IDS = range(1,13)
PHASES = ("explore","validation","later")
BOUNDS = (168, *(int((bars.stamp(s)-bars.T0)//3600) for s in ("2025-12","2026-06","2026-12")))
SYMBOLS = tuple(c+"USDC" for c in COINS)
FEEDS = ("usdc","usdt")
CLOCKS = ("r1","first_slot")
CASES = sim.CASES
need(BOUNDS[-1]==bars.N and SYMBOLS == tape.ECO and sim.START == 8_000_000, "R1 contract")
EMPTY = ""
TIME_CATEGORIES = ("no_entry","late_entry","all_ontime","no_exit","late_exit")
DIFFS = ("both_blank","same","added","replaced","lost")


def utc(index):
    return bars.T0 + index*3600


def ticks():
    for phase, lo, hi in zip(PHASES, BOUNDS[:-1], BOUNDS[1:], strict=True):
        for i in range(lo,hi,6):
            yield phase, i, hi


def decision_series(native, alt):
    # No execution, outcome or date beyond the decision is passed to pick().
    need(native.quote=="USDC" and alt.quote=="USDT", "signal inputs")
    mood = features.moodseries(read(MOOD))
    for phase,i,end in ticks():
        yesterday = mood.get(utc(i)//86400*86400-86400)
        c = tuple(native.feature(j,i,rules.row) for j in range(7))
        t = tuple(alt.feature(j,i,rules.row) for j in range(7))
        shared = tuple(t[j] if c[j] is not None else None for j in range(7))
        masks = [sum((1<<j) for j,v in enumerate(vs) if v is not None) for vs in (c,t)]
        picks = [(rules.pick(arm,c,native.syms,yesterday),rules.pick(arm,t,alt.syms,yesterday),
                  rules.pick(arm,shared,alt.syms,yesterday)) for arm in IDS]
        yield phase,i,end,masks,picks


def category(j, k):
    if j is None:
        return "both_blank" if k is None else "added"
    if k is None:
        return "lost"
    return "same" if j == k else "replaced"


def name(j):
    return COINS[j] if j is not None else ""


def status(book, j, i):
    need(book.quote=="USDC", "execution requires USDC")
    first = book.first[j][i]
    return "none" if first == 255 else "late" if first else "on_time"


def scheduled(book, j, i, h, cut):
    need(book.quote=="USDC", "USDC prices only")
    a, b = i+1, i+1+h
    if b >= cut:
        return "boundary",None,None,None
    entry, sale = status(book,j,a),status(book,j,b)
    kind = (("no_entry" if entry=="none" else "late_entry") if entry!="on_time"
            else ("no_exit" if sale=="none" else "late_exit") if sale!="on_time" else "all_ontime")
    interior = None not in book.rows[j][a+1:b]
    return kind, entry, sale, interior


def describe(ctr,outcome):
    kind,entry,sale,interior = outcome
    ctr["count"] += 1
    ctr[kind] += 1
    if entry is not None:
        ctr["eligible"] += 1
        ctr["open_"+entry] += 1
        ctr["exit_"+sale] += 1
        ctr["both_present"] += int("none" not in (entry,sale))
        ctr["both_and_continuous"] += int("none" not in (entry,sale) and interior)
        ctr["timely_and_continuous"] += int(kind=="all_ontime" and interior)


def check_timing(q):
    n = q["eligible"]
    need(q["boundary"]+n == q["count"] and n == sum(q[k] for k in TIME_CATEGORIES), "timing totals")
    need(all(sum(q[k+t] for t in ("none","late","on_time")) == n for k in ("open_","exit_")), "timing stage")
    need(0 <= q["timely_and_continuous"] <= q["all_ontime"] <= q["both_present"] <= n, "timing bounds")


def sale(book, j, i, h, convention):
    need(book.quote == "USDC" and convention in CLOCKS, "USDC prices only")
    a, b = i+1, i+1+h
    if book.usdc(j,a) is None:
        return "no_entry",a,None
    if convention=="first_slot" and status(book,j,a)=="late":
        return "late_entry",a,None
    purchased = book.usdc(j,a)[0]
    for k in range(a,b):
        bar = book.usdc(j,k)
        if bar is None:
            return "missing_hold",k,None
        if bar[2] <= purchased*.85:
            return "stop",k,min(.85,bar[0]/purchased)
    terminal = book.usdc(j,b)
    if terminal is None:
        return "missing_exit",b,None
    if convention=="first_slot" and status(book,j,b)=="late":
        return "late_exit",b,None
    return "time",b,terminal[0]/purchased


def account(book, arm, signals, lo, hi, case, convention):
    need(book.quote == "USDC", "paper portfolio cannot consume USDT")
    h = rules.HOLD[arm-1]
    tag,bp,fee = case
    cash = peak = sim.START
    draw = 0
    busy = -1
    gap = None
    log, flags = [], Counter()
    last = -1
    for i, j in signals:
        need(lo <= i < hi and i > last and i%6 == 0, "tick order")
        last = i
        flags["ticks"] += 1
        if j is None:
            continue
        flags["picks"] += 1
        if busy >= i:
            flags["busy"] += 1
            continue
        if i+1+h >= hi:
            flags["boundary"] += 1
            continue
        stake = sim.position(cash, fee)
        if not stake:
            flags["small"] += 1
            continue
        reason,k,ratio = sale(book,j,i,h,convention)
        flags[reason] += 1
        if reason in ("no_entry","late_entry"):
            continue
        if ratio is None:
            gap = (utc(i), SYMBOLS[j], utc(i+1), utc(k), reason, stake)
            break
        need(busy < i < i+1 <= k < hi and 420000 <= stake <=620000
             and stake+2*fee <= min(820000,cash//10), "sizing or overlap")
        pnl = sim.cost(stake, ratio, bp, fee)
        cash += pnl
        peak = max(peak,cash)
        draw = max(draw,peak-cash)
        busy = k
        log.append([utc(i),SYMBOLS[j],utc(i+1),utc(k),reason,stake,format(ratio,".17g"),pnl,cash])
    gains = [r[7] for r in log]
    need(sum(gains) == cash-sim.START and cash >= 0, "settlement")
    sol = COINS.index("SOL")
    bench = None
    if all(status(book,sol,t)=="on_time" or (convention=="r1" and book.usdc(sol,t)) for t in (lo+1,hi-1)):
        bench = sim.cost(sim.LIMIT,book.usdc(sol,hi-1)[0]/book.usdc(sol,lo+1)[0],bp,fee)
    need(flags["picks"] == sum(k for label,k in flags.items() if label not in ("ticks","picks")), "decisions")
    return dict(n=len(log),wins=sum(g>0 for g in gains),draw=draw,closed_net=sum(gains),
                net=None if gap else sum(gains),end=None if gap else cash,hold=bench,
                no_best=sum(gains)-max(gains) if len(gains)>1 and not gap else None,
                gap=gap,counts=dict(flags)),log


def save(path, payload):
    path = D / path
    need(path.parent == D and path == path.resolve(), "unsafe name")
    if not path.exists():
        with path.open("xb") as file:
            file.write(payload)
    need(read(path,12_000_000)==payload, "saved artifact changed "+path.name)
    return sha(payload)


def csvdata(rows, compact=False):
    buf=io.StringIO()
    w=csv.writer(buf,lineterminator="\n")
    w.writerows(rows)
    content=buf.getvalue().encode("ascii")
    return gzip.compress(content,compresslevel=6,mtime=0) if compact else content
