"""One-shot coverage of previously completed windows. Run under Python 3.12 with -B -I -S."""
from pathlib import Path
import collections
import datetime
import hashlib
import importlib.util
import json
import os
import sys
import time

HERE = Path(__file__).resolve().parent
LAB = HERE.parent
ROOT = LAB.parents[1]
APP = ROOT / "outputs/crypto_consensus"
LIVE = APP / "runtime/mainnet"
TESTED = LAB / "entry_clock/boundary3/scratch"
REF = LAB / "teams/watch_lot_check/check.py"
CHECKER_HASH = "48a6eb2d854b566bf0ba99dc8a26c9ea326aec37d2b41875429936bdcea748a4"
FROZEN = HERE / "Design.json"
BASE = int(datetime.datetime(2026, 12, 28, 14, 15, tzinfo=datetime.UTC).timestamp())
INPUTS = ("Plan.md", "match.py", "observe.py", "test_watch.py", "report.py", "test_report.py")
SOURCES = ("core/pipeline.py", "core/models.py", "core/voting_engine.py", "core/storage.py",
           "agents/common.py", "agents/market.py", "agents/proof.py", "agents/trade.py",
           "data/entry_quotes.py", "live/watch.py", "live/tokens.py", "core/limits.py",
           "data/market_checks.py", "data/migration.py", "core/evidence_status.py")
sys.path.insert(0, str(HERE))
import match as m
sys.path.pop(0)
need = m.need
need(Path(m.__file__).resolve() == HERE / "match.py")
need(sys.version_info[:2] == (3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode, "python")


def local(f, limit=4_000_000):
    need(f.resolve() == f and f.is_relative_to(ROOT) and f.is_file() and 0 < f.stat().st_size <= limit, "file")
    b = f.read_bytes()
    need(0 < len(b) <= limit)
    return b


def readcheck():
    need(m.sha(local(REF)) == CHECKER_HASH)
    spec = importlib.util.spec_from_file_location("lot_replica", REF)
    chk = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(chk)
    need(Path(chk.__file__).resolve() == REF and m.sha(local(REF)) == CHECKER_HASH)
    return chk.totals


def bounds(n):
    need(type(n) is int and 0 <= n <= 3)
    return BASE + n * 7200, BASE + (n+1) * 7200


def method():
    need(m.sha(local(REF)) == CHECKER_HASH)
    return dict(files={k:m.sha(local(HERE/k)) for k in INPUTS},
                contract={k:m.sha(local(TESTED/k)) for k in SOURCES},
                checks=CHECKER_HASH, windows=[list(bounds(i)) for i in range(4)])


def verify_source():
    return all(m.sha(local(TESTED/k)) == m.sha(local(APP/k)) for k in SOURCES)


def watching():
    flag = LIVE / "DISARM"
    return (LIVE == LIVE.resolve() and flag == flag.resolve() and flag.is_file()
            and not (LIVE / "STOP").exists())


def persist(f, v):
    need(f == f.resolve() and f.parent == HERE)
    raw = m.enc(v) + b"\n"
    with f.open("xb") as h:
        h.write(raw)
        h.flush()
        os.fsync(h.fileno())
    need(local(f) == raw)
    return m.sha(raw)


def verified(pin):
    b = local(FROZEN)
    need(pin == m.sha(b))
    d = json.loads(b)
    need(d["method"] == method() and d["utc"] < BASE)


def unique(pairs):
    obj = {}
    for key, v in pairs:
        need(key not in obj, "duplicate_key")
        obj[key] = v
    return obj


def files():
    need(LIVE == LIVE.resolve() and LIVE.is_relative_to(ROOT))
    out = {}
    for s in (".3", ".2", ".1", ""):
        path = LIVE / ("decisions"+s+".jsonl")
        need(path == path.resolve(), "file")
        if path.is_file():
            stat = path.stat()
            need(stat.st_size <= 9*1024*1024, "size")
            out[path] = (stat.st_ino, stat.st_size)
    need(LIVE/"decisions.jsonl" in out, "file")
    return out


def read(a,b):
    prior = files()
    rows = []
    for f, (_, bound) in prior.items():
        with f.open("rb") as io:
            raw = io.read(bound)
        need(len(raw) == bound and (not raw or raw.endswith(b"\n")), "tail")
        for line in raw.splitlines():
            v = json.loads(line, object_pairs_hook=unique)
            need(type(v) is dict and m.number(v.get("at"), 1), "unlocated")
            if a <= v["at"] < b:
                rows.append(m.parse(v, a))
    now = files()
    need(now.keys()==prior.keys() and all(now[p][0] == k and now[p][1] >= n for p,(k,n) in prior.items()), "rotation")
    return rows


def horizon(rows, length=7200):
    times = sorted(q[-1]["t"] for q in rows)
    need(times and 0 <= times[0] <= 120 and length-120 <= times[-1] < length, "end_coverage")
    need(all(y-x <= 180 for x,y in zip(times,times[1:])), "interior_coverage")


def fail(val):
    allowed = {"incompatible_record", "invalid_time", "evidence", "ballots", "tally", "duplicate", "duplicate_key",
               "end_coverage", "interior_coverage", "rotation", "unlocated", "size", "file", "tail"}
    return val if type(val) is str and val in allowed else "invalid_observation"


def segment(a,b):
    result = {"state":"missing"}
    if not verify_source():
        return dict(state="version")
    if not watching():
        return dict(state="not_watching")
    try:
        rows = read(a,b)
        horizon(rows, b-a)
        results = m.measure(rows, readcheck())
        result = dict(state="measured", result=results)
    except (KeyError, TypeError, ValueError, OverflowError, RecursionError, OSError, AttributeError) as exc:
        if type(exc) is ValueError and exc.args[:1] in (("independent_count",),("invariant",)):
            raise RuntimeError("aggregation or independent check failed") from None
        result = dict(state=fail(exc.args[0] if exc.args else None))
    if not verify_source():
        return dict(state="version")
    if not watching():
        return dict(state="not_watching")
    return result


def summarize(pins, pin):
    need(len(pins) == 4)
    available, states, totals = [], [], m.measure([], readcheck())
    for i,h in enumerate(pins):
        p = HERE/f"Window-{i}.json"
        if h == "missing":
            need(not p.exists())
            states.append("not_observed")
            continue
        raw = local(p)
        need(h == m.sha(raw))
        x = json.loads(raw)
        need(x["window"]==i and x["pin"]==pin and x["utc"] >= bounds(i)[1]+30)
        states.append(x["state"])
        if x["state"] == "measured":
            available.append(i)
            for g,fields in m.validate(x["result"]).items():
                need(totals[g].keys()==fields.keys())
                for k, value in fields.items():
                    totals[g][k] += value
    result = m.validate(totals) if available else None
    print("sum", persist(HERE/"Summary.json", dict(pin=pin, parts=pins, states=states,
         available=available, total=result)), states)
    if result:
        print(result)


def main(args):
    mode = args[0]
    if mode == "dry":
        need(time.time() < BASE and not FROZEN.exists())
        # A closed twenty-minute engineering sample, outside every measured window.
        start = BASE - 3300
        need(time.time() > start+1230)
        print("source", verify_source(), "watching", watching())
        sample = segment(start,start+1200)
        print("outside study", sample["state"])
        if sample["state"] == "measured":
            print("valid", sample["result"]["scope"]["rows"])
        return
    if mode == "freeze":
        need(time.time() < BASE and verify_source() and not FROZEN.exists())
        d = method()
        need(time.time() < BASE)
        print("sealed", persist(FROZEN, dict(method=d, utc=int(time.time()))))
        return
    pin=args[1]
    verified(pin)
    if mode == "summary":
        need(time.time() >= bounds(3)[1]+30)
        summarize(args[2:],pin)
    else:
        need(mode=="take" and len(args)==3)
        i=int(args[2])
        a,b=bounds(i)
        p=HERE/f"Window-{i}.json"
        need(time.time() >= b+30 and not p.exists())
        for j in range(i):
            earlier = HERE/f"Window-{j}.json"
            if earlier.is_file() and json.loads(local(earlier))["state"] == "version":
                raise RuntimeError("version changed")
        obs=segment(a,b)
        verified(pin)
        h=persist(p,dict(window=i, pin=pin, utc=int(time.time()), **obs))
        print("observed",i,h,obs["state"])
        print(obs.get("result",{}))


if __name__ == "__main__":
    main(sys.argv[1:])
