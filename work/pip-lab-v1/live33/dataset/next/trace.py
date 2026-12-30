"""PIP-468 follow-up. Observe a sealed, unchanged PIP-464 replay in this process only."""
from collections import Counter, defaultdict
import csv
from datetime import UTC, datetime
from decimal import Decimal as D, localcontext
from hashlib import sha256
import io
import json
from pathlib import Path
from runpy import run_path
import sys


HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
IDEAS = LAB / "live33/ideas"
ENGINE = LAB / "relay128/ideas/retest/primary.py"
PLAN = LAB / "relay128/ideas/breadth/Schedule.csv"
SUPPLEMENT = LAB / "progress50/robustness/round61/extension/Delta.csv"
RUN = "a04a449f67fe1ad71676eca3209532460bf139326c55b997b28f6db856e92562"
PINS = {
    "live33/ideas/Run.json":RUN,
    "live33/ideas/cross.py":"948f9a56a7c885451d90cd4985f04c5f2ba9b4d168c86e60756cf7bf48595d6c",
    "live33/ideas/inputs.py":"1b9a8949b51e49e61c96799155889ab49d8ecda1f4123aa45c99986f2d08d355",
    "live33/ideas/diagonal.py":"47e1076b0b07b08d9cc9c5c503c61935754536b4d8c0ce65da5e582b122633d5",
    "live33/ideas/residual/inventory.py":"4f910382c496caa1c0d597c2955514cd025fab527a6c1f4571380548c83f8f4d",
    "relay128/ideas/retest/primary.py":"6558f6aaa125f8687b1e0f1004196800539ec3b18b3649280e2887bae44a95b8",
    "relay128/ideas/breadth/Schedule.csv":"f194086a83480e943a079bb411b6e233962528cc6c8618a206c40de0d74fa53c",
    "progress50/robustness/round61/extension/Delta.csv":"b08f467bd44bd75a0ccd986052cdbe4cf871bb6dcc6989763e24d9e44cc03171",
}
H = 3600
END = 1796083200
FEEDS = ("kucoin", "binance")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(path):
    require(0 < path.stat().st_size < 5_000_000, "unexpected length")
    return sha256(path.read_bytes()).hexdigest()


def manifest(rows):
    return sha256("".join(",".join(r) + "\n" for r in sorted(rows)).encode("ascii")).hexdigest()


def stamp(t):
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%MZ")


def utc(t):
    n = int(datetime.fromisoformat(t).timestamp())
    require(stamp(n) == t and n % H == 0, "bad UTC timestamp")
    return n


def read(p):
    with p.open("r", encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f, strict=True)


def identity(r):
    return tuple(r[k] for k in ("window", "signal", "execution", "micro", "decision"))


def index(name):
    out = {}
    for r in read(IDEAS / name):
        k = identity(r)
        require(k not in out and k[1] != k[2] and k[1] in FEEDS and k[2] in FEEDS, "repeated key")
        out[k] = r
    return out


class Watch:
    """Only profile Decimal input reads in the pinned implementation."""
    def __init__(self, uses):
        self.uses = list(uses.items())
        self.current = None
        self.position = 0
        self.preflight = set()
        self.calls = {}
        self.engine = str(ENGINE)

    def hook(self, frame, event, returned):
        if event not in ("call","return"):
            return
        fn = frame.f_code
        name = fn.co_name
        if name not in ("lookup","number","evaluate") or fn.co_filename != self.engine:
            return
        if name == "lookup":
            if event == "call":
                require(self.current is None, "nested appointment")
                k, r = self.uses[self.position]
                v = frame.f_locals
                info = v["info"]
                require((info["window"],info["feed"],str(info["micro"]),info["decision"],info["symbol"])
                        == (k[0],k[2],k[3],k[4],r["symbol"]) and v["cap"] == D(r["cap"])
                        and v["hold"] == int(r["hours"]), "appointment changed")
                self.current = k, r
                self.position += 1
            else:
                k, r = self.current
                require(returned and returned[0] == r["status"], "lookup status changed")
                require((k in self.calls) == (r["origin"] == "cross_new"), "cache state")
                self.current = None
            return
        if event != "call":
            return
        if name == "evaluate":
            k, r = self.current
            require(k not in self.calls and r["origin"] == "cross_new", "unexpected evaluation")
            self.calls[k] = []
            return
        parent = frame.f_back
        v = frame.f_locals
        # Python 3.12 executes the three OLC conversions inside market's
        # generator frame. Keep every other unrecognized price read fatal.
        if (parent.f_code.co_name == "<genexpr>" and parent.f_code.co_filename == self.engine
                and parent.f_back.f_code.co_name == "market"):
            parent = parent.f_back
        if parent.f_code.co_name == "market":
            data = v["data"]
            f = (data["feed"], data["symbol"], data["hour"], v["name"])
            require(f not in self.preflight and not self.calls, "preflight reuse or clock")
            self.preflight.add(f)
        elif parent.f_code.co_name == "price":
            k, r = self.current
            access = parent.f_locals
            t = access["t"]
            f = (k[2], r["symbol"], stamp(t), v["name"])
            require(f in self.preflight and access["field"] == f[-1]
                    and access["hours"][t] is v["data"]
                    and parent.f_back.f_code.co_name == "evaluate", "read escaped the admitted book")
            self.calls[k].append(f)
        else:
            require(v["name"] not in ("open", "low", "close"), "unknown price access")


def observe(uses):
    require(sys.getprofile() is None, "profile hook occupied")
    for path, pin in PINS.items():
        require(digest(LAB / path) == pin, path)
    run = json.loads((IDEAS / "Run.json").read_bytes())
    for name, pin in run["files"].items():
        require(digest(IDEAS / name) == pin, name)
    dispatch = run_path(str(IDEAS / "cross.py"))
    watch = Watch(uses)
    try:
        sys.setprofile(watch.hook)
        replay = dispatch["compute"]()
    finally:
        sys.setprofile(None)
    require({k:sha256(data).hexdigest() for k,data in replay.items()} == run["files"],
            "instrumented replay differs from frozen output")
    require(watch.current is None and watch.position == len(uses) == 1604
            and len(watch.calls) == 372 and len(watch.preflight) == 37920 * 3,
            "unexpected trace scope")
    return watch, run


def chronology(uses, sales, schedule):
    """Check that a future result did not fund or replace an earlier entry."""
    states = {}
    tested = Counter()
    seen, sold = set(), set()
    for row in read(IDEAS / "Reviews.csv"):
        k = identity(row)
        prefix = k[:4]
        start = utc("2025-08-01T00:00Z" if k[0] == "full" else "2026-08-01T00:00Z")
        expected, cash, pending = states.get(prefix, (start, D(8), None))
        d = utc(k[-1])
        symbol, hold = schedule[k[1],k[-1]]
        require((d, row["symbol"], row["hours"]) == (expected, symbol, hold), "decision grid")
        if pending and utc(pending["exit"]) < d:
            cash += D(pending["credit"])
            require(cash == D(pending["settled"]), "early credit")
            pending = None
        if not symbol:
            status = "blank"
        elif pending:
            status = "busy"
        elif d + (1 + int(hold)) * H >= END:
            status = "late"
        else:
            r = uses[k]
            require((symbol, hold) == (r["symbol"],r["hours"])
                    and D(r["cap"]) == min(D("0.62"), cash / 10), "future-dependent cap")
            seen.add(k)
            status = r["status"]
            if status == "ok":
                pending = sales[k]
                require(utc(pending["entry"]) == d + H and
                        d + H <= utc(pending["exit"]) <= d + (1 + int(hold))*H < END,
                        "trade chronology")
                cash -= D(pending["debit"])
                require(cash >= 0, "borrowed")
                sold.add(k)
                status = "bought"
        require(row["status"] == status, "unexpected status or early reuse")
        tested[status] += 1
        states[prefix] = d + 6*H, cash, pending
    require(seen == set(uses) and sold == set(sales) and len(states) == 8 and
            all(t == END and (not p or utc(p["exit"]) < END) for t, _, p in states.values()),
            "incomplete timeline")
    return dict(sorted(tested.items()))


def pattern(k, row, sale):
    d, h = utc(k[-1]), int(row["hours"])
    out = [(d-H,"close","prior_close")]
    if row["status"] != "close":
        out.append((d+H,"open","entry_open"))
    if row["status"] == "ok":
        t = utc(sale["exit"])
        for x in range(d+H,t,H):
            out.extend([(x,"low","stop_test"),(x,"close","interim_mark")])
        if sale["reason"] == "stop":
            require(t < d + (h+1)*H, "stop after expiry")
            out.extend([(t,"low","stop_test"), (t,"open","stop_open")])
        else:
            require(sale["reason"] == "time" and t == d + (h+1)*H, "normal exit")
            out.append((t,"open","expiry_open"))
    else:
        require(sale is None, "refusal was booked")
    return [((k[2], row["symbol"], stamp(t), field), role) for t,field,role in out]


def category(k, row, schedule):
    other, hold = schedule[k[2],k[-1]]
    if not other:
        return "execution_blank"
    if other != row["symbol"]:
        return "different_symbol"
    return "same_symbol_other_hold" if hold != row["hours"] else "same_symbol_same_hold"


def csv_bytes(header, rows):
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return output.getvalue().encode("utf-8")


def trace():
    uses, sales = index("Uses.csv"), index("Sales.csv")
    schedule = {(r["feed"],r["decision"]):(r["symbol"],r["hours"]) for r in read(PLAN)}
    supplement = {(r["feed"],r["symbol"],r["hour"]) for r in read(SUPPLEMENT)}
    with localcontext() as context:
        context.prec = 50
        watch, run = observe(uses)
        timeline = chronology(uses, sales, schedule)
    timeline_fields = run_path(str(HERE / "coverage/check.py"))["fields"]()
    require(set(timeline_fields) == set(watch.calls), "timeline differs")
    preflight_keys = {a[:3] for a in watch.preflight}
    ready = json.loads((HERE.parent / "Ready.json").read_bytes())
    require(manifest(preflight_keys) == ready["union"]["full"]["sha256"]
            and len(preflight_keys & supplement) == 5200, "wrong union")
    possible, raw, disposition = set(), [], []
    total, delta_reads = Counter(), Counter()
    fields, groups, stages = {}, {}, {}
    for k, calls in watch.calls.items():
        r, sale = uses[k], sales.get(k)
        stages[k] = sale["reason"] if sale else r["status"]
        groups[k] = category(k,r,schedule)
        planned = pattern(k,r,sale)
        require(calls == [f for f, _ in planned] and set(calls) == timeline_fields[k],
                "read set or ordering differs from independent timeline")
        fields[k] = set(calls)
        d, h = utc(k[-1]), int(r["hours"])
        possible.update((k[2],r["symbol"],stamp(d + off*H)) for off in (-1, *range(1,h+2)))
        for number, (f, role) in enumerate(planned,1):
            source = "extension" if f[:3] in supplement else "archive"
            total[role] += 1
            if source == "extension":
                delta_reads[role] += 1
            raw.append((*k,r["symbol"], number, f[2], f[3], role, source))
        extra = [f for f in calls if f[:3] in supplement]
        disposition.append((*k,r["symbol"],r["hours"],groups[k], stages[k], len(calls),
                            len(extra), len({f[:3] for f in extra}), int(bool(sale))))

    def describe(subset):
        keys = list(subset)
        booked = [k for k in keys if k in sales]
        use = set().union(*(fields[k] for k in keys))
        need = {k for k in keys if any(f[:3] in supplement for f in fields[k])}
        dep = {f for f in use if f[:3] in supplement}
        return {"appointments":len(keys),"booked":len(booked),"hours":len({f[:3] for f in use}),
                "fields":len(use),"extension_hours":len({f[:3] for f in dep}),
                "extension_fields":len(dep), "extension_appointments":len(need),
                "extension_booked":len(need.intersection(booked))}

    combined = set().union(*fields.values())
    require(len(possible) == 7340 and len(possible & supplement) == 2942
            and {f[:3] for f in combined} <= possible <= preflight_keys, "potential denominator")
    header = ["window","signal","execution","micro","decision","symbol"]
    outputs = {
        "Reads.csv":csv_bytes(header+["ordinal","hour","field","role","source"],raw),
        "Appointments.csv":csv_bytes(header+["hours","nomination","stage","reads",
            "extension_reads","extension_hours","booked"],disposition)}
    result = {"id":"PIP-468-read-trace", "sources":PINS, "exact_replay":run["files"],
              "preflight":{"unique_hours":len(preflight_keys), "field_reads":len(watch.preflight),
                           "extension_hours":len(preflight_keys & supplement)},
              "crossed_review_status":timeline, "lookups":len(uses), "cache":run["crossed_statuses"],
              "possible_hours":len(possible),"possible_extension_hours":len(possible & supplement),
              "potential_hours_sha256":manifest(possible), "calls":len(raw),
              "calls_by_role":dict(sorted(total.items())), "extension_calls_by_role":dict(sorted(delta_reads.items())),
              "unique_fields_sha256":manifest(combined),
              "extension_fields_sha256":manifest(f for f in combined if f[:3] in supplement),
              "all":describe(fields), "booked":describe(k for k in fields if k in sales),
              "unbooked":describe(k for k in fields if k not in sales),
              "by_nomination":{x:describe(k for k,v in groups.items() if v == x) for x in sorted(set(groups.values()))},
              "by_stage":{x:describe(k for k,v in stages.items() if v == x) for x in sorted(set(stages.values()))},
              "outputs":{p:sha256(b).hexdigest() for p,b in outputs.items()},
              "fresh_sales":0,"trade_authority":False}
    return result, outputs


if __name__ == "__main__":
    result, files = trace()
    for path, data in files.items():
        require((HERE / path).read_bytes() == data, "changed trace " + path)
    require(result == json.loads((HERE / "Dependencies.json").read_text("utf-8")), "trace changed")
    print("PIP-468 replay matched all four frozen tables and all 372 appointment timelines")
