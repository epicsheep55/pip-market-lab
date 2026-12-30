"""Read prior certified public calendars. No external dependencies."""
from collections import Counter
from datetime import UTC, datetime
from fractions import Fraction as F
import hashlib
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEAMS = HERE.parent
IDS = {"Adaptive": "moving_size", "Monthly": "moving_policy"}
EXPECTED = {"Adaptive": (124,124,83), "Monthly": (66,25,21)}
PINS = {
    "Adaptive": "32486656dc737bbe07d13294f0f2214b776ad7421e488361a846accae6615d1f",
    "Monthly": "24fa15ad0cd81ce2caf2c94764c933a56b9ac430d6144547b4b8f7c325d1bc28"
}
INPUTS = {
    "Adaptive": ("Receipt.json","Paths.json","Seal.json","SourceCheck.json","Match.json"),
    "Monthly": ("Receipt.json","Paths.json","Clock.json","Preflight.json","second_reader/Match.json")
}
FIELDS = ("decision","symbol","entry","sale","reason","ratio_hex")
MONTHS = [f"2025-{m:02}" for m in range(8,13)] + [f"2026-{m:02}" for m in range(1,12)]
CUTS = [int(datetime.fromisoformat(m+"-01T00:00:00+00:00").timestamp())
        for m in ("2025-08","2026-02","2026-08","2026-12")]
MICRO = 1_000_000
CENT = 10_000
START = 40_000
COSTS = {"free": (F(1), F(0)), "standard": (F(998,1000)**2,F(31,10000))}


def check(ok, label="failed invariant"):
    if not ok:
        raise ValueError(label)


def utc():
    return datetime.now(UTC).isoformat()


def month(ts):
    return datetime.fromtimestamp(ts,UTC).strftime("%Y-%m")


def iso(ts):
    return datetime.fromtimestamp(ts,UTC).strftime("%Y-%m-%dT%H:%MZ")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def packed(x):
    return (json.dumps(x, sort_keys=True,indent=2,allow_nan=False)+"\n").encode("ascii")


def write(name, data, verify=False):
    check(Path(name).name==name)
    target = HERE/name
    check(target.resolve()==target)
    raw = data if isinstance(data,bytes) else packed(data)
    if not verify and not target.exists():
        with target.open("xb") as stream:
            stream.write(raw)
    check(target.read_bytes()==raw, "mismatch "+name)
    return digest(raw)


def files():
    result = {s:digest((HERE/s).read_bytes()) for s in ("Plan.md","sources.py","score.py","run.py")}
    for family, names in INPUTS.items():
        for name in names:
            item = TEAMS/IDS[family]/name
            result[item.relative_to(TEAMS).as_posix()] = digest(item.read_bytes())
    return result


def ratio(h):
    f = float.fromhex(h)
    check(math.isfinite(f) and f>0 and f.hex()==h,"missing or invalid ratio")
    return F.from_float(f)


def rounded_trade(equity, fraction, fee, h):
    # The archival implementation uses this exact binary64 multiplication order.
    f = int(fee*MICRO)
    principal = min(equity*fraction.numerator//fraction.denominator,equity//10-2*f)//CENT*CENT
    check(principal>0 and principal+2*f<=equity//10, "constrained budget")
    mult = .998**2 if f else 1.
    gross = math.floor(principal*float.fromhex(h))-principal
    credit = math.floor(principal*mult*float.fromhex(h))-f
    debit = principal+f
    return [equity,principal,debit,credit,gross,credit-debit,equity+credit-debit]


def validate(events, counts):
    check(len(events)==sum(counts),"wrong count")
    prior = CUTS[0]-1
    by_block = [0,0,0]
    for d,s,entry,sale,why,h in events:
        check(type(d)==type(entry)==type(sale)==int,"timestamps")
        check(d>prior and d%21600==0 and entry==d+3600 and entry<=sale and sale%3600==0,
              "overlap or chronology")
        check(s.endswith("USDT") and why in ("time","stop"),"event")
        ratio(h)
        i = sum(d>=t for t in CUTS)-1
        check(0<=i<3 and sale<CUTS[i+1],"outside period or open at checkpoint")
        by_block[i] += 1
        prior = sale
    check(tuple(by_block)==counts, "boundary counts")


def get_calendar(family):
    base = TEAMS/IDS[family]
    raw = {s:(base/s).read_bytes() for s in INPUTS[family]}
    check(digest(raw["Receipt.json"])==PINS[family],"earlier release changed")
    docs = {s:json.loads(v) for s,v in raw.items()}
    receipt = docs["Receipt.json"]
    for name in raw:
        if name in receipt["files"]:
            check(digest(raw[name])==receipt["files"][name], "prior "+name)
    cases = docs["Paths.json"]
    prior = cases["moving|standard"]
    events = [r[:6] for r in prior["trades"]]
    check(len(cases)==6)
    for case in cases.values():
        check([r[:6] for r in case["trades"]]==events and case["full"]["first_block"] is None,
              "different prior trade dates")
    validate(events,EXPECTED[family])
    if family=="Adaptive":
        check(digest(raw["Seal.json"])==receipt["seal"])
        check(digest(raw["SourceCheck.json"])==docs["Seal.json"]["design"]["files"]["SourceCheck.json"])
        source = docs["SourceCheck.json"]
        observed = (json.dumps(events,sort_keys=True,separators=(",",":"))+"\n").encode("ascii")
        check(source["record_digest"]==digest(observed) and source["verified"]==len(events))
        check(docs["Match.json"]["lead"]==docs["Match.json"]["peer"]==digest(raw["Paths.json"]))
        hours = source["asset_hours"]
    else:
        source = docs["Clock.json"]
        check([[item[k] for k in FIELDS] for item in source["entries"]]==events)
        check(all(v["missing"]==0 for v in source["coverage"].values()))
        check(docs["second_reader/Match.json"]["files"]["Paths.json"]==digest(raw["Paths.json"]))
        hours = sum(v["symbol_hours"] for v in source["coverage"].values())
        check(hours==docs["Preflight.json"]["symbol_hours"])
    check(hours==81816)
    control = {k:row["ratio_hex"] for k,row in source["sol"].items()}
    for h in control.values():
        ratio(h)
    balance = START*MICRO
    for row in prior["trades"]:
        stage = rounded_trade(balance,F(31,400),COSTS["standard"][1],row[5])
        check(stage==row[6:], "archived trade mismatch")
        balance = stage[-1]
    for item in prior["monthly"]:
        period = item["month"]
        rows = [r for r in prior["trades"] if month(r[3])==period]
        check(sum(r[11] for r in rows)==item["net"] and len(rows)==item["n"])
    check([m["month"] for m in prior["monthly"]]==MONTHS)
    return events,control,dict(source=IDS[family],checked_prices=len(events),unpriced=0,
           settled_at_checkpoints=True,by_window=list(EXPECTED[family]),previous_hourly_coverage=hours,
           symbols=dict(Counter(t[1] for t in events)),stops=sum(t[4]=="stop" for t in events),
           carried_entries=sum(month(t[2])!=month(t[3]) for t in events),
           archived_trade_fields_matched=len(events)*7,
           original_month_net_micro=[m["net"] for m in prior["monthly"]],
           original_year_end_micro=prior["year"]["end"],original_full_end_micro=balance,
           original_month_net_agreement=True,sol=control)

