"""Read only the operator's anonymous artifacts. Never import the observer."""
import json, math, re, runpy
from pathlib import Path
from hashlib import sha256

HOME = Path(__file__).resolve().parent
OP = HOME.parents[1] / "operator"
START, END = 17738, 17749
CYCLES = list(range(START, END+1))
BASE = {
    "First.json": "ddadc7a00c9ef18e0d740e39df65edb66e0fbe8c4379618350a5c83c3b137517",
    "ready.json": "6cedb76daab5af1edcda971cf12a08637c4fcc6ad728be8a058e3c1318509ac3",
    "screens/17738.json": "060a7ec875e2b32fa64526a41b89e37f5e7745093a59bd8d93d0aee35cc1b57d",
}
SCHEMA = {
    "observer": "acdcd85f273ebdaa0564c100736c4eb4d831011ae4a65ab0c88d89d45b9ce14d",
    "classifier": "bfa8c688bc781869899a053ff5a830123b7a8d13e5554c9b452a98dc61801e36",
}
STATES = set("safety_skipped skipped no_candidates failed recent expired invalid pending stale".split())
SKIPS = set("safety recency account chart deferral setup no_reader".split())


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(raw):
    return sha256(raw).hexdigest()


def vocab():
    source = OP.parent / "route_class/classify.py"
    require(digest(source.read_bytes()) == SCHEMA["classifier"], "classifier changed")
    require(digest((OP/"observe.py").read_bytes()) == SCHEMA["observer"], "observer changed")
    fixed = runpy.run_path(str(source))
    return set(fixed["_EXACT"].values()) | {r[2] for r in fixed["_IMPACT"]} | {"entry_http","exit_http","unknown"}


def pairs(items):
    obj = dict(items)
    require(len(obj) == len(items), "duplicate key")
    return obj


def nonfinite(_):
    raise ValueError("nonfinite")


def parse(raw):
    require(0 < len(raw) <= 8192, "size")
    obj = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_constant=nonfinite)
    require(type(obj) is dict, "document")
    return obj


def keys(obj, spec):
    require(type(obj) is dict and set(obj) == set(spec.split()), "unexpected fields")


def integer(x, limit, lo=0):
    require(type(x) is int and lo <= x <= limit, "counter")


def clock(x):
    require(type(x) in (float, int) and 0 < x < 253402300800 and math.isfinite(x), "clock")


def counts(obj):
    c = obj["counts"]
    keys(c, "candidates complete fresh_until_ms holds now_ms omissions reports requested risk_outage workers")
    clock(obj["at"])
    integer(obj["cycle"], END, START)
    n = c["candidates"]
    integer(n, 3)
    integer(c["workers"], 12)
    integer(c["holds"], 6)
    integer(c["now_ms"], 253402300800000, math.ceil(obj["at"]*1000))
    integer(c["fresh_until_ms"], math.ceil((obj["at"]+60)*1000))
    require(type(c["risk_outage"]) is bool, "risk type")
    for x in (obj["skipped"], obj["failed"], c["complete"], c["requested"]):
        integer(x, n)
    require(n == obj["skipped"] + c["requested"] and c["requested"] == obj["failed"] + c["complete"], "quote accounting")
    require((c["complete"] == 0) == (c["fresh_until_ms"] == 0), "quote deadline")
    if c["reports"] is None or c["omissions"] is None:
        require(n and c["reports"] is None and c["omissions"] is None, "unknown reports")
    else:
        integer(c["reports"], n)
        integer(c["omissions"], n)
        require(c["reports"] + c["omissions"] == n, "report accounting")
    return n


def screen_check(s, allowed):
    keys(s, "at counts cycle failed gate label_totals price_marks projected quote_health row_counts skipped state technical_pass")
    n = counts(s)
    for key in ("price_marks","projected","quote_health","technical_pass"):
        require(type(s[key]) is bool, "state type")
    require(s["state"] in STATES, "quote state")
    require(type(s["gate"]) is str and re.fullmatch("[a-z_]{1,48}", s["gate"]), "gate state")
    labels = s["label_totals"]
    require(type(labels) is dict and set(labels) <= allowed, "route labels")
    for value in labels.values():
        integer(value, n, 1)
    require(sum(labels.values()) == n and labels.get("complete",0) == s["counts"]["complete"], "route totals")
    tagged = sum(labels.get(k,0) for k in SKIPS)
    require(tagged <= s["skipped"] <= tagged + labels.get("unknown",0), "skip count")
    return CRITIC["check"](s)


CRITIC = runpy.run_path(str(HOME/"critic/check.py"))
COVERAGE = runpy.run_path(str(HOME/"coverage/check.py"))


def read_packet(whole=False):
    allowed = vocab()
    expected = CYCLES if whole else CYCLES[:1]
    files, objects, screens = {}, {}, []
    for name in ["First.json","ready.json", *(f"screens/{c}.json" for c in expected)]:
        path = OP/name
        require(path.resolve() == path, "source path")
        if not path.is_file() and name not in BASE:
            continue
        raw = path.read_bytes()
        files[name] = digest(raw)
        require(name not in BASE or BASE[name] == files[name], "anchor changed")
        obj = parse(raw)
        if name.startswith("screens/"):
            screen_check(obj, allowed)
            require(name == f'screens/{obj["cycle"]}.json', "file and cycle")
            screens.append(obj)
        objects[name] = obj
    first, ready = objects["First.json"], objects["ready.json"]
    keys(first, "approved at counts cycle failed published skipped vetoed vote_counts")
    keys(ready, "at ballots cycle first_observed_cycle healthy independent_readiness verified warnings watch_only")
    n = counts(first)
    integer(first["approved"], n)
    integer(first["vetoed"], n)
    integer(ready["warnings"], 2**53)
    require(ready["healthy"] is True, "readiness")
    require(re.fullmatch("[0-9a-f]{64}", ready["verified"]) is not None, "readiness digest")
    CRITIC["reconcile"](first,ready,screens[0])
    require(first["counts"]["now_ms"] <= screens[0]["counts"]["now_ms"],"first clock")
    for left, right in zip(screens,screens[1:]):
        require(left["counts"]["now_ms"] < right["counts"]["now_ms"], "chronology")
    return first, ready, screens, files


def build(whole=False):
    first, ready, screens, files = read_packet(whole)
    seq = COVERAGE["check"](first,ready,screens)
    totals = {}
    for field, names in (("counts","candidates complete requested"),("row_counts","ballots matched unmatched reference approved entered"),(None,"skipped failed")):
        for key in names.split():
            totals[key] = sum((s[field] if field else s).get(key,0) for s in screens)
    for key in ("reports","omissions"):
        values=[s["counts"][key] for s in screens]
        totals[key]=None if None in values else sum(values)
    issues=[s["cycle"] for s in screens if s["row_counts"].get("matched",0)!=s["counts"]["candidates"]
            or s["row_counts"].get("ballots",0)!=12*s["counts"]["candidates"] or not s["projected"]
            or s["counts"]["workers"]!=12]
    return dict(scope="final" if whole else "first", before=START-1,cycles=[s["cycle"] for s in screens],
                files=files, sequence=seq, totals=totals, discrepancies=issues,
                aggregate_complete=seq["complete_sequence"] and not issues,
                individual_identities_recomputed=False,source_schema=SCHEMA)


def encode(obj):
    return (json.dumps(obj, sort_keys=True, indent=2, allow_nan=False)+"\n").encode()


def save(whole=False):
    raw=encode(build(whole))
    dest=HOME / ("Receipt.json" if whole else "FirstReceipt.json")
    if not dest.exists():
        with dest.open("xb") as f:
            f.write(raw)
    require(raw==dest.read_bytes(),"receipt changed")
    print(dest.name,digest(raw))
