"""Offline paired sequence audit. Standard library plus the local tape checker.

Run with Python -B. No generated files. Join by world, one-based cycle, arm and
asset. Treat each selected identity as an opaque label; do not infer independent
policy selection from the supplied before/after records.
"""
import sys
sys.dont_write_bytecode = True

from collections import Counter, defaultdict
from hashlib import sha256
from itertools import zip_longest
import gzip
import json
import re

from check_sequences import BASE, MAX_LINE, audit, file_hash, index, integer, loads, need, tape_rows

ARMS = ("base", "preview")
GATES = ("hint","eligible","supported","strict")
FLOW = ("received","same","current","written","warning","eligible","supported","strict")
RESERVES = ("none","unlisted","time","reserved","not-selected")


def listing(xs, context):
    need(type(xs) is list and all(index(i) for i in xs)
         and len(set(xs)) == len(xs), context)
    return xs


def ledger_rows(path, digest):
    n = 0
    with gzip.open(path, "rb") as f:
        while True:
            raw = f.readline(MAX_LINE + 1)
            if not raw:
                break
            need(n < 2880 and len(raw) <= MAX_LINE, "invalid ledger length")
            digest.update(raw)
            d = loads(raw)
            need(type(d) is dict and d.keys() == {"world","cycle",*ARMS}, "ledger root fields")
            need(integer(d["world"]) and integer(d["cycle"]), "ledger coordinate type")
            need((d["world"],d["cycle"]) == (n // 120, n % 120 + 1), "ledger gap or duplicate")
            yield d
            n += 1
    need(n == 2880, "ledger row count")


def raw_key(o):
    return (o["i"], o["venue"], o["direct"], o["program"], o["issuer"], o["revision"])


def reserve(r, offers, visible, before):
    x = r["retry"]
    if x is None:
        return "none"
    if x not in offers:
        return "unlisted"
    if x not in visible:
        return "time"
    return "reserved" if x in before else "not-selected"


def position(sequence, i):
    return sequence.index(i)+1 if i in sequence else None


def audit_order(a, r, offers, arm):
    visible = [i for i, o in offers.items() if 0 <= o["age"] <= 120]
    need(listing(a["visible"], "visible") == visible, "visible order")
    available = listing(a["available"], "available")
    need(set(available) <= set(visible), "available visibility")
    before, after = (listing(a[f], f) for f in ("before","after"))
    need(1 <= len(before) == len(after) <= 3 and set(before+after) <= set(visible), "seats")
    changes = [n for n,(x,y) in enumerate(zip(before,after),1) if x != y]
    need(len(changes) <= 1, "extra change")
    need((a["rank"] is None or integer(a["rank"])) and a["rank"] == next(iter(changes), None), "changed rank")
    state = reserve(r, offers, visible, before)
    need(a["reserve"] == state, "reserve")
    need((r["retry"] in after) == (state == "reserved"), "retry displaced or annexed")
    if changes and arm == "preview":
        need(after[changes[0]-1] in available, "preview outside survivors")
    need(type(a["slots"]) is list and len(a["slots"]) == len(after), "slot count")
    for i,s in zip(after,a["slots"]):
        need(type(s) is dict and index(s["i"]) and s["i"] == i, "slot membership or order")
        need(type(s["identity"]) is str and re.fullmatch("[0-9a-f]{20}", s["identity"]), "opaque identity")
        for key, seq in (("input_rank",visible),("available_rank",available)):
            v = s[key]
            need((integer(v) or v is None) and v == position(seq,i), key)
    need(integer(a["venues"]) and a["venues"] == len({offers[i]["venue"] for i in after}), "venue breadth")


PIN = {
    "sequence2-lock.json":"ff7b80d7b579f1e0dafee5e0e75ac6ad5849421d5727f057c9ccc2f943104bad",
    "ledger-lock.json":"d7844c087975100233f1168fbb98051023d3174f2fb3d6aa1a102c1c1124680d",
    "matched.ndjson.gz":"61e1b603c0b964de6e1ad70e58a55d8035edbd483beba44d213e028b132bc794",
}
DECODED = "e5dbca0b7828ce7509705793d80aa82a96e137d80588277ec5a032c8c2fcce14"


def pinned():
    for name,h in PIN.items():
        path = BASE / name
        need(path.stat().st_size <= 64*2**20 and file_hash(path) == h, "unverified "+name)


def bit(x):
    return type(x) is int and x in (0,1)


def opportunity(o, age, warnings):
    return int(o["venue"] == "pumpswap" and 0 <= age <= 90
               and not o["apparent_risk"] and not o["rejected"] and o["i"] not in warnings)


class State:
    def __init__(self):
        self.last = {}
        self.mark = {}
        self.warning = set()

    def step(self,r,offers,a,arm,forward,reverse):
        audit_order(a,r,offers,arm)
        after = a["after"]
        slots = {s["i"]:s for s in a["slots"]}
        need(integer(a["nominal"]) and a["nominal"] == 3 and integer(a["idle"])
             and a["idle"] == 3-len(slots), "idle or nominal")
        need(integer(a["deferred"]) and 0 <= a["deferred"] <= len(offers), "deferred")
        need(integer(a["removed"]) and 0 <= a["removed"] <= 12, "removed")
        current_keys = {i:raw_key(o) for i,o in offers.items()}
        self.mark = {i:t for i,t in self.mark.items() if i in current_keys and current_keys[i] == self.last.get(i)}
        self.last = current_keys
        self.warning.update(r["notice"])
        need(listing(a["warnings"],"warnings") == sorted(self.warning & offers.keys()), "initial warnings")
        for field,key in (("original_hints","before"),("hints","after")):
            hs = a[field]
            expected = [opportunity(offers[i],offers[i]["age"],self.warning) for i in a[key]]
            need(type(hs) is list and all(bit(x) for x in hs) and hs == expected,
                 f"{field} expected {expected}, got {hs}")
        by_lag = defaultdict(list)
        for i in offers:
            p = r["replies"][str(i)]
            need(integer(p["lag"]) and 0 <= p["lag"] < 30, "lag")
            by_lag[p["lag"]].append(i)

        for lag, group in sorted(by_lag.items()):
            for i in group:
                p = r["replies"][str(i)]
                if p["revision"]:
                    self.mark.pop(i,None)
                if p["late"] or (i in slots and not p["drop"] and p["severity"]):
                    self.warning.add(i)
            for i in group:
                if i not in slots:
                    continue
                o,p,s = offers[i],r["replies"][str(i)],slots[i]
                token = s["identity"]
                key = current_keys[i]
                need(forward.setdefault(key,token) == token and reverse.setdefault(token,key) == key,
                     "identity collision or instability")
                age = o["age"] + lag
                need(integer(s["lag"]) and s["lag"] == lag and integer(s["age"]) and s["age"] == age,
                     "receipt clock")
                need(bit(s["hint"]) and s["hint"] == a["hints"][after.index(i)], "slot hint")
                received, same = not p["drop"], not p["revision"]
                current = received and same and age <= 120
                source = r["clock"]-o["age"]
                written = current and (i not in self.mark or self.mark[i] < source)
                if written:
                    self.mark[i] = source
                eligible = current and bool(opportunity(o,age,self.warning))
                supported = eligible and p["proof"]
                strict = supported and p["route"] and p["safety"]
                flags = (received, same, current, written, i in self.warning, eligible, supported, strict)
                for field,want in zip(FLOW,flags):
                    need(s[field] is want, f"i={i} {field} expected {want}, got {s[field]}")
        need(listing(a["end_warnings"],"end warnings") == sorted(self.warning & offers.keys()), "end warnings")


class Block:
    def __init__(self):
        self.counts = Counter()
        self.seen = defaultdict(set)

    def observe(self, r, offers, ledger):
        w, d = r["world"], self.counts
        d["cycles"] += 1
        d["offers"] += len(offers)
        d["nominal"] += 3
        d["retry_listed"] += r["retry"] in offers
        d["retry_unlisted"] += r["retry"] is not None and r["retry"] not in offers
        records = {}
        for arm in ARMS:
            a = ledger[arm]
            slots = a["slots"]
            n = len(slots)
            k = arm+"_"
            d[k+"attempts"] += n
            d[k+"vacant"] += 3-n
            d[k+"used"+str(n)] += 1
            d[k+"venues"] += len({offers[i]["venue"] for i in a["after"]})
            d[k+"rotate"] += a["before"] != a["after"]
            d[k+"visible"] += len(a["visible"])
            d[k+"available"] += len(a["available"])
            d[k+"reserve_"+a["reserve"]] += 1
            d[k+"original"] += sum(a["original_hints"])
            d[k+"hint"] += sum(a["hints"])
            for f in FLOW:
                d[k+f] += sum(s[f] for s in slots)
            records[arm] = {s["i"]:s for s in slots}
            for s in slots:
                i = s["i"]
                o = offers[i]
                for f in ("chosen", *GATES):
                    if f == "chosen" or s[f]:
                        self.seen[k+f+"_keys"].add((w,raw_key(o)))
                        self.seen[k+f+"_mints"].add((w,i))
                        self.seen[k+f+"_issuers"].add((w,o["issuer"]))

        a, b = records["base"], records["preview"]
        d["extra_preview_rows"] += len(b) > len(a)
        d["extra_preview_attempts"] += max(0,len(b)-len(a))
        d["fewer_preview_rows"] += len(b) < len(a)
        d["fewer_preview_attempts"] += max(0,len(a)-len(b))
        d["unequal_before"] += ledger["base"]["before"] != ledger["preview"]["before"]
        d["unequal_after"] += a.keys() != b.keys()
        for flag in ("chosen", *GATES):
            x = {i for i,s in a.items() if flag == "chosen" or s[flag]}
            y = {i for i,s in b.items() if flag == "chosen" or s[flag]}
            d[flag+"_lost"] += len(x-y)
            d[flag+"_gained"] += len(y-x)
            d[flag+"_common"] += len(x&y)
            d[flag+"_lost_on_shared"] += len((x-y) & b.keys())
            d[flag+"_gained_on_shared"] += len((y-x) & a.keys())

    def result(self):
        d, seen = self.counts.copy(), self.seen
        for arm in ARMS:
            k = arm+"_"
            for g in RESERVES:
                d[k+"reserve_"+g] += 0
            n1,n2,n3 = [d[k+"used"+str(i)] for i in (1,2,3)]
            for i in (1,2,3):
                d[k+"used"+str(i)] += 0
            need(n1+n2+n3 == d["cycles"] and n1+2*n2+3*n3 == d[k+"attempts"], "attempt split")
            need(2*n1+n2 == d[k+"vacant"] == d["nominal"]-d[k+"attempts"], "vacancy split")
            need(sum(d[k+"reserve_"+g] for g in RESERVES) == d["cycles"], "retry split")
            need(d[k+"reserve_unlisted"] == d["retry_unlisted"], "unlisted retry split")
            need(d[k+"reserve_time"] + d[k+"reserve_reserved"] + d[k+"reserve_not-selected"]
                 == d["retry_listed"], "listed retry split")
        for flag in ("chosen", *GATES):
            measure = "attempts" if flag == "chosen" else flag
            need(d[flag+"_lost"]+d[flag+"_common"] == d["base_"+measure], "baseline split")
            need(d[flag+"_gained"]+d[flag+"_common"] == d["preview_"+measure], "preview split")
            for kind in ("keys", "issuers", "mints"):
                col = flag+"_"+kind
                a,b = seen["base_"+col], seen["preview_"+col]
                d["base_"+col] = len(a)
                d["preview_"+col] = len(b)
                d[col+"_ever_lost"] = len(a-b)
                d[col+"_ever_gained"] = len(b-a)
        return dict(d)


def run():
    pinned()
    tape = audit()
    source = sha256()
    decoded = sha256()
    path = BASE / "matched.ndjson.gz"
    blocks = defaultdict(Block)
    forward, reverse = {}, {}
    w3c43 = {}
    for a,l in zip_longest(tape_rows(BASE / "worlds.ndjson.gz",source), ledger_rows(path,decoded)):
        need(a is not None and l is not None, "unmatched row")
        r, offers = a
        w,c = r["world"],r["cycle"]
        half = 1 + (c > 60)
        need((w,c) == (l["world"],l["cycle"]), "coordinate mismatch")
        if c == 1:
            states = {arm:State() for arm in ARMS}
        for arm in ARMS:
            try:
                states[arm].step(r,offers,l[arm],arm,forward,reverse)
                if w == 3 and c == 43:
                    w3c43[arm] = {k:l[arm][k] for k in ("before","after","deferred","idle","reserve")}
            except (ValueError,TypeError,KeyError,AssertionError,ArithmeticError) as e:
                raise ValueError(f"world {w} cycle {c} {arm}: {e}; fields {list(l[arm])}; sample {str(l[arm])[:650]}") from e
        for key in ("all", f"h{half}", f"w{w:02}", f"w{w:02}h{half}"):
            blocks[key].observe(r,offers,l)
    need(decoded.hexdigest() == DECODED and source.hexdigest() == tape["sha256"]["raw"], "raw hash")
    pinned()
    counts = {k:v.result() for k,v in sorted(blocks.items())}
    need(len(counts) == 75, "block support")
    return {"scope":"Sequence2 accounting only, supplied decisions and ranks, no policy reproduction",
            "first_run":"Fixed three-seat run halted at world 3 cycle 43. These results use only the revised diagnostic.",
            "ledger_raw":decoded.hexdigest(),"identity_pairs":len(forward),
            "diagnostic_w3c43":w3c43,"counts":counts}


if __name__ == "__main__":
    try:
        report = run()
        count = report["counts"]
        if "--full" not in sys.argv:
            cols = ("attempts","vacant","original","hint","venues","received","current","written",
                    "eligible","supported","strict","supported_keys","supported_issuers")
            def pair(x):
                return [[x[a+"_"+c] for c in cols] for a in ARMS]
            report["short_columns"] = cols
            report["arm_order"] = ARMS
            report["world_halves"] = {k:pair(v) for k,v in count.items() if k.startswith("w")}
            report["counts"] = {k:v for k,v in count.items() if not k.startswith("w")}
        print(json.dumps(report,separators=(",",":")))
    except (OSError, ValueError, TypeError, KeyError, IndexError, ArithmeticError, EOFError, RecursionError) as err:
        print("FAILED",str(err),file=sys.stderr)
        sys.exit(1)
