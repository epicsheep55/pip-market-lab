"""Index checked one-day lots and refusals without simulating old accounts."""
from bisect import bisect_left
from collections import Counter, defaultdict
from decimal import Decimal as D
import csv

ORDER = ("daily", "crossed", "round25", "unextended", "archive")


def rows(path):
    with path.open("r", encoding="ascii", newline="") as stream:
        yield from csv.DictReader(stream, strict=True)


def path_id(r):
    return (r["window"], r.get("signal", ""), r.get("execution") or r["feed"],
            r.get("mode", "daily"), int(r["micro"]))


def cache_key(c, lot, cap):
    return lot if cap == c.TICKET else lot + (cap,)


def provenance(path, folder):
    if folder == "round25":
        return folder
    if path[3] == "continuation":
        return "unextended"
    return "daily" if path[1] == path[2] else "crossed"


def validate(c, rec, lot, cap, rule):
    feed, micro, stamp, symbol = lot
    c.integrity(rec, stamp, micro)
    opened, closed, reason, q, buy, sell, debit, credit, net, gross = rec
    entry, end = c.v.epoch(opened), c.v.epoch(closed)
    assert entry == c.v.epoch(stamp) + c.H and entry <= end <= entry+c.DAY < c.U
    assert (reason == "time") == (end == entry+c.DAY)
    assert buy % rule.tick == sell % rule.tick == 0
    assert not c.v.bounds(rule, buy, q, False) and not c.v.bounds(rule, sell, q, False)
    assert not c.v.bounds(rule, c.v.ticked(buy*c.v.STOP, rule, 10, False), q, False)
    assert debit <= cap < debit + rule.step*buy*(1+c.v.FEE)
    return end


class Days:
    def __init__(self, c, rules):
        self.c = c
        self.rules = rules
        self.cache = {}
        self.counts = Counter()
        self.uses = Counter()
        self.new = []

    def add(self, key, status, record, label):
        assert status in ("ok", "open", "close")
        assert (status == "ok") == (record is not None)
        if key in self.cache:
            assert self.cache[key][:2] == (status, record), ("conflicting checked price", key)
            self.counts[label+"_duplicate"] += 1
            if ORDER.index(label) < ORDER.index(self.cache[key][2]):
                self.cache[key] = (status, record, label)
        else:
            self.cache[key] = (status, record, label)
            self.counts[label+"_unique"] += 1

    def ledger(self, folder, label):
        c = self.c
        exits = defaultdict(list)
        settled = defaultdict(list)
        entries = defaultdict(list)
        for row in rows(folder / "Sales.csv"):
            path = path_id(row)
            entry, exit_time = row["entry"], row["exit"]
            assert not exits[path] or exits[path][-1] < row["decision"]
            assert row["decision"] < entry <= exit_time
            entries[path].append(entry)
            exits[path].append(exit_time)
            settled[path].append(D(row["settled"]))
            if int(row.get("extended", "0")):
                self.counts[label+"_extensions_excluded"] += 1
                continue
            cap = D(row["cap"])
            record = c.norm(row)
            assert cap == c.v.terms(D(row["settled"])-record[8])
            lot = path[2], path[4], row["decision"], row["symbol"]
            validate(c, record, lot, cap, self.rules[lot[3]])
            self.add(cache_key(c, lot, cap), "ok", record, provenance(path, label))
        for row in rows(folder / "Reviews.csv"):
            if row["status"] not in ("close", "open"):
                continue
            path = path_id(row)
            stamp = row["decision"]
            n = bisect_left(exits[path], stamp)
            assert n == bisect_left(entries[path], stamp)
            cap = c.v.terms(settled[path][n-1] if n else D(8))
            lot = path[2], path[4], stamp, row["symbol"]
            assert c.v.epoch(stamp)+25*c.H < c.U
            self.add(cache_key(c, lot, cap), row["status"], None, provenance(path, label))

    def older(self):
        for key, (status, rec, _) in self.c.previous()[0].items():
            assert len(key) == 4 and key[0] in self.c.SOURCES2 and key[1] in self.c.TERMS
            self.add(key, status, rec, "archive")

    def lookup(self, info, cash, market):
        c = self.c
        cap = c.v.terms(cash)
        lot = tuple(info[k] for k in ("feed", "micro", "decision", "symbol"))
        key = cache_key(c, lot, cap)
        rule = self.rules[lot[3]]
        if key in self.cache:
            status, rec, used = self.cache[key]
        else:
            row = dict(**info, cap=cap)
            try:
                status, rec, used = c.initial(market, rule, lot, cash, self.cache)
            except c.Absent as error:
                state = "unresolved" if error.debit else "missing"
                self.new.append(dict(**row, status=state, **dict.fromkeys(c.SOLD, "")))
                self.new[-1]["debit"] = error.debit
                self.uses["withheld"] += 1
                raise
            assert used == "computed" and self.cache[key][:2] == (status, rec)
            terms = dict(zip(c.SOLD, rec, strict=True)) if rec else dict.fromkeys(c.SOLD, "")
            self.new.append(dict(**row, status=status, **terms))
        self.uses[used] += 1
        if status == "ok":
            validate(c, rec, lot, cap, rule)
        else:
            assert status in ("close", "open") and rec is None
        return status, rec, used
