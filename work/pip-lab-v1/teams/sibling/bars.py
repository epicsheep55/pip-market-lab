"""Comparable hourly observations with missing periods kept as None."""
import calendar
from collections import Counter
import csv
from decimal import Decimal as D
from datetime import datetime, timezone
import gzip
import io
from itertools import groupby
import math
import re
from struct import Struct
from zipfile import ZipFile

from inputs import COINS, MONTHS, TAPE, membership, need, read, verified


def stamp(ym):
    return int(datetime.fromisoformat(ym+"-01").replace(tzinfo=timezone.utc).timestamp())


T0 = stamp("2025-01")
END = stamp("2026-12")
N = (END-T0)//3600
UNIT = 1_000_000
BAR = Struct("<7d")
NUMBER = re.compile(r"[0-9]{1,16}(?:[.][0-9]{1,12})?")


class Book:
    def __init__(self, quote):
        self.quote = quote
        self.syms = tuple(s+quote for s in COINS)
        self.rows = [[None]*N for _ in COINS]
        self.first = [bytearray([255])*N for _ in COINS]
        self.details = {s:Counter() for s in self.syms}

    def insert(self, j, t, values, first):
        idx = (t-T0)//3600
        need(T0 <= t < END and t % 3600 == 0 and self.rows[j][idx] is None, "hour")
        o,h,l,c,q,n,b = map(float,values)
        need(all(map(math.isfinite,(o,h,l,c,q,n,b))) and n.is_integer() and
             0 < l <= min(o,c) <= max(o,c) <= h and min(n,q) > 0 and 0 <= b <= q, "bar")
        need(first in range(0,60,5) or (first == 254 and self.syms[j] == "SOLUSDT"), "opening offset")
        self.rows[j][idx] = BAR.pack(o,h,l,c,q,n,b)
        self.first[j][idx] = first

    def feature(self,j,i,fn):
        need(168 <= i <= N, "history")
        values = self.rows[j][i-168:i]
        if None in values:
            return None
        return fn([BAR.unpack(row) for row in values])

    def usdc(self, j, i):
        need(self.quote == "USDC" and 0 <= j < 7 and 0 <= i < N, "USDC required")
        bar = self.rows[j][i]
        return BAR.unpack(bar) if bar is not None else None

    def finish(self):
        for j,symbol in enumerate(self.syms):
            missing = self.rows[j].count(None)
            ctr = self.details[symbol]
            need(sum(ctr[k] for k in ("missing","invalid","inactive")) == missing, "gap accounting")
            need(sum(ctr[k] for k in ("ok","sparse")) + missing == N, "published bars")
        return self


def gzrows(path):
    with gzip.open(io.BytesIO(read(path)), "rt", encoding="ascii") as src:
        yield from csv.reader(src, strict=True)


def native():
    tape = Book("USDC")
    for j, symbol in enumerate(tape.syms):
        rows = gzrows(TAPE / (symbol+".csv.gz"))
        need(next(rows) == "t o h l c q n b".split(), "hourly header")
        previous = -1
        for line in rows:
            t = int(line[0])
            need(t > previous and t%3600 == 0, "native time")
            previous = t
            if T0 <= t < END:
                tape.insert(j,t,line[1:],0)
    rows = gzrows(TAPE / "quality.csv.gz")
    need(next(rows) == "symbol t status slots active_slots first_active last_active active_mask invalid_slots".split(),
         "quality header")
    cursor = [0]*7
    for sym,utc,status,n,active,first,last,mask,err in rows:
        j = tape.syms.index(sym)
        t = int(utc)
        if not T0 <= t < END:
            continue
        i = (t-T0)//3600
        need(t%3600 == 0 and i == cursor[j], "quality dates")
        cursor[j] += 1
        bits = int(mask)
        need(0 <= bits < 4096 and bits.bit_count() == int(active), "slot mask")
        tape.details[sym][status] += 1
        if tape.rows[j][i] is not None:
            need(status in {"sparse","ok"} and int(n) == 12 and not int(err) and bits > 0, "contract")
            need((status == "ok") == (bits == 4095), "sparse")
            need(int(first) == ((bits&-bits).bit_length()-1)*5 and int(last) == (bits.bit_length()-1)*5, "activity")
            tape.first[j][i] = int(first)
            if int(first):
                tape.details[sym]["late"] += 1
        else:
            need(status in {"inactive","invalid","missing"}, "gap type")
    need(cursor == [N]*7, "native quality length")
    return tape.finish()


def parse(r, step, start, stop):
    need(r and r[0].isdigit(), "clock")
    t, frac = divmod(int(r[0]), UNIT)
    need(not frac and start <= t < stop and t%step == 0, "slot date")
    if (len(r) != 12 or r[6] != str((t+step)*UNIT-1) or not r[8].isdigit()
        or not all(NUMBER.fullmatch(r[k]) for k in (1,2,3,4,5,7,9,10))):
        return t, None, True
    o,h,l,c,v,q,bv,b = (D(r[k]) for k in (1,2,3,4,5,7,9,10))
    n = int(r[8])
    if not (0 < l <= min(o,c) <= max(o,c) <= h and 0 <= bv <= v and 0 <= b <= q):
        return t, None, True
    if not n:
        return t, None, bool(v or q or h != l)
    if not v or not q:
        return t, None, True
    return t, (o,h,l,c,q,n,b), False


def slots(raw, name, step, start, stop):
    prev = start-1
    with ZipFile(io.BytesIO(raw)) as z:
        need(z.namelist() == [name], "ZIP header")
        with z.open(name) as member, io.TextIOWrapper(member, encoding="ascii", newline="") as stream:
            for line in csv.reader(stream, strict=True):
                t, b, invalid = parse(line,step,start,stop)
                need(t > prev, "duplicate or reversed timestamp")
                prev = t
                yield t, b, invalid
    need(prev >= start, "empty month")


def hour(items, step):
    expected = 3600//step
    if any(z[2] for z in items):
        return "invalid",None,255
    if len(items) != expected:
        return "missing",None,255
    active = [(t,v) for t,v,_ in items if v is not None]
    if not active:
        return "inactive",None,255
    v = [r for t,r in active]
    bar = (v[0][0],max(x[1] for x in v),min(x[2] for x in v),v[-1][3],
           sum(x[4] for x in v),sum(x[5] for x in v),sum(x[6] for x in v))
    return ("ok" if len(active)==expected else "sparse"),bar,(active[0][0]%3600//60 if step == 300 else 254)


def alternative(manifest):
    tape = Book("USDT")
    for token, month, step, path in membership():
        j = COINS.index(token)
        stats = tape.details[tape.syms[j]]
        start = stamp(month)
        stop = start + calendar.monthrange(*map(int,month.split("-")))[1] * 86400
        raw, check = verified(path)
        need(check == manifest[path.name], "input digest")
        lines = slots(raw, path.stem+".csv", step, start, stop)
        prev = start
        for t, batch in groupby(lines, lambda x:(x[0]//3600)*3600):
            stats["missing"] += (t-prev)//3600
            prev = t+3600
            records = list(batch)
            stats["input_rows"] += len(records)
            stats["inactive_slots"] += sum(not valid and v is None for _,v,valid in records)
            status, bar, first = hour(records,step)
            stats[status] += 1
            if bar is not None:
                tape.insert(j,t,bar,first)
                if step == 300 and first:
                    stats["late"] += 1
        stats["missing"] += (stop-prev)//3600
    return tape.finish()
