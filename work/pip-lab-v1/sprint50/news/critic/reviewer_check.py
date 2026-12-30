"""Independent in-memory receipt checks. No reader import, clock, capture, or account inputs."""
import hashlib
import json
import runpy
import sys
from copy import deepcopy
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
LEAD = HERE.parent
F = runpy.run_path(str(HERE / "check.py"))
R = runpy.run_path(str(LEAD / "review.py"))
assert R["VERSION"] == F["PIN"]
SLOTS = {"opening":15, "later":20}


def encode(x):
    return (json.dumps(x, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("ascii")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def ns(ts):
    assert ts.endswith("Z")
    base = datetime.fromisoformat(ts[:-1]) - datetime(1970,1,1)
    return (base.days * 86400 + base.seconds) * 10**9 + base.microseconds * 1000


def packet(mode="both"):
    a, first, b, second, expected = F["fixture"]()
    a["news_start"] = "2026-12-31T09:00:00Z"
    first["panel"]["news_complete"] = True
    second.update(holdings={}, selection=None)
    models = {"opening":first,"later":second}
    for k, source in (("opening",a),("later",b)):
        hour = SLOTS[k]
        source.update(slot=k, symbols=sorted(source["symbols"]), checked=F["stamp"](hour,"08"),
                      started=F["stamp"](hour,"04"), provider=F["stamp"](hour,"08"),
                      open=True, research_only=True, feed="iex", currency="USD", orders=0)
        panel = models[k]["panel"]
        panel.update(open=True, research_only=True, orders=0, trade_candidates=[], feed="IEX",
                     seen_utc=source["seen"], market_clock_utc=source["provider"], requested=21,
                     received=len(source["quote_page"]["quotes"]))
        panel["rows"].sort(key=lambda r:r["symbol"])
        for row in panel["rows"]:
            if row["status"] == "research price":
                row["age_ms"] = 1000
    if mode in ("absent","zero"):
        b = second = None
        for k in ("AAPL","AMZN"):
            expected["results"][k] = F["two_shares"](None)
        expected.update(elapsed_ns=None,fixed_priced=0)
    if mode == "zero":
        a["quote_page"]["quotes"] = {}
        first["panel"].update(research_prices=0,received=0,
                              rows=[dict(symbol=k,status="missing") for k in a["symbols"]])
        first["selection"].update(news=None,control=None,reason="no fresh price after publication",
                                  priced_publications=0,source=None,published=None,revised=None)
        first["holdings"] = {k:dict(size=0,status="no price") for k in F["FIXED"]}
        expected.update(tagged=None,control=None,overlap=[],selection=first["selection"]["reason"],
                        results={k:deepcopy(expected["results"]["GOOGL"]) for k in F["FIXED"]})
    expected["validation"] = F["load_audit"]()(a,first,b,second,expected)
    def read_model(raw):
        # Isolate the lead's byte and reporting layer by supplying fixed expected decisions.
        return deepcopy(models[raw["slot"]])
    lower = {k:ns(F["stamp"](h,"00")) for k,h in SLOTS.items()}
    s = dict(encode=encode, ns=ns, SLOTS=lower, derive=read_model,
             inside=lambda k,t: lower[k] <= t < lower[k]+180*10**9,
             M=dict(decode=json.loads,guard=dict(EXPECTED={},compare=lambda *unused: {})),
             outcome=lambda x,y: deepcopy(expected))
    files = {}
    for k, source in (("opening",a),("later",b)):
        if source is None:
            continue
        start = dict(slot=k, time=F["stamp"](SLOTS[k],"02"), version=F["PIN"],
                     opening=digest(files["opening.seal.json"]) if k=="later" else None)
        files[k+".started"] = encode(start)
        files[k+".raw.json"] = encode(source)
        files[k+".json"] = encode(dict(source=source, raw_hash=digest(encode(source)),
                                       checked=models[k], start=start, guard={}, version=F["PIN"]))
        files[k+".seal.json"] = encode(dict(slot=k, recorded=F["stamp"](SLOTS[k],"12"),version=F["PIN"],
                                          hashes={t:digest(files[k+t]) for t in (".started",".raw.json",".json")}))
    files["Result.json"] = encode(expected)
    return s, files


def run():
    s, files = packet()
    read = R["review"]
    baseline = read(s,files)
    assert baseline["pair"]["state"] == "unpriced comparison"
    coverage = baseline["prices"]["coverage"]
    assert [coverage["fixed_"+k] for k in ("locked","priced","unpriced","no_entry")] == [3,1,2,1]
    assert baseline["prices"]["holdings"]["AAPL"]["shortage"] == 1
    assert baseline["cash"]["results"]["AAPL"]["cases"]["5"]["net_usd"] is None
    assert baseline["cash"]["results"]["AMZN"]["cases"]["5"]["net_usd"] == [-11,5]
    partial = {k:v for k,v in files.items() if k.startswith("opening.")}
    assert read(s,partial)["prices"]["coverage"]["fixed_priced"] is None
    assert read(s,partial | {"later.incomplete":b""})["cash"] is None
    pending = read(s,{k:v for k,v in files.items() if k != "Result.json"})
    assert pending["cash"] is None and len(pending["prices"]["unscored_later_panel"]) == 21
    missing = read(*packet("absent"))
    assert missing["later_expiry_needs_review"] and missing["prices"]["coverage"]["fixed_unpriced"] == 3
    assert missing["cash"]["results"]["AAPL"]["cases"]["20"]["net_usd"] is None
    empty = read(*packet("zero"))
    assert empty["state"] == "no quantity to price" and not empty["later_expiry_needs_review"]
    assert empty["prices"]["coverage"]["fixed_no_entry"] == 4
    rejected = {}
    for label, name, path, value in (
        ("altered count", "Result.json", ("validation","covered"), 4),
        ("boolean for integer", "Result.json", ("fixed_priced",), True),
        ("missing reason", "Result.json", ("results","GOOGL","why"), "under one share"),
        ("invented no-entry net", "Result.json", ("results","GOOGL","cases"), {"5":{"net":"1"}}),
        ("incorrect publication", "opening.json", ("checked","selection","published"), F["stamp"](15,"10")),
        ("incorrect revision", "opening.json", ("checked","selection","revised"), F["stamp"](15,"11")),
        ("incorrect publisher", "opening.json", ("checked","selection","source"), "benzinga"),
        ("incorrect news count", "opening.json", ("checked","selection","publications"), 0),
        ("incorrect completeness", "opening.json", ("checked","selection","complete"), False),
        ("incorrect status", "opening.json", ("checked","holdings","AAPL","status"), "no price"),
        ("incorrect quote rejection", "opening.json", ("checked","panel","rows",8,"status"), "old"),
        ("seal preceding receipt", "later.seal.json", ("recorded",), F["stamp"](20,"10")),
        ("late initial seal", "opening.seal.json", ("recorded",), F["stamp"](20,"01")),
        ("wrong parent", "later.started", ("opening",), "other")
    ):
        trial = files.copy()
        value_map = json.loads(files[name])
        target = value_map
        for k in path[:-1]:
            target = target[k]
        target[path[-1]] = value
        trial[name] = encode(value_map)
        # Recompute the local digest to ensure proof differences reach the replay comparison.
        if name in ("opening.json","later.started"):
            slot, suffix = name.split(".")
            key = slot + ".seal.json"
            proof = json.loads(trial[key])
            proof["hashes"]["."+suffix] = digest(trial[name])
            trial[key] = encode(proof)
        try:
            read(s,trial)
        except ValueError as exc:
            rejected[label] = str(exc)
        else:
            raise AssertionError(label)
    return dict(scope="Fictional report and receipt checks with fixed expected decisions, no collector",
                observations=0, reviewer="News worker 4", rejected=rejected,
                fixture_coverage=coverage, unsealed_or_pending_scored=False,
                zero_quantity=empty["state"], missing_later=missing["state"],
                expiry_needs_review=missing["later_expiry_needs_review"],
                files={name:digest((LEAD/name).read_bytes()) for name in
                       ("review.py","cash/projection.py","quotes/reasons.py","flow/flow.py",
                        "critic/check.py","critic/reviewer_check.py")})


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2] == (3,12)
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    print(json.dumps(run(), indent=2))
