"""One offline projection. No access to a scanner, raw ballots, accounts or operator analysis."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SAMPLE = HERE.parents[1]/"steps"/"diagnosis"
PLAN = "fe196c85e61651edabfcd26d161bfdf08a3e59287ac00e3a16da7f3dd4ecbe6d"
START = int(datetime(2026,12,29,22,32,tzinfo=timezone.utc).timestamp())
END = START+300
MARKET = ("dex","confirmed","source","same_mint","same_pool","covered")
FLAGS = MARKET+("migration","rug","macro","veto","quote")
REASONS = ("macro_reason","quote_reason","inferred")
TAGS = set(("safety no_sale availability chart deferred impact timeout expired cooldown throttled "
            "no_quote http extra_asset bridge split wrong_pool unsupported threshold unverified "
            "malformed invalid inconsistent missing unavailable verified other").split())
VOTES = set("approved equity macro_missing market migration portfolio size cost no_fee".split())
VOTES.update("route_"+name for name in TAGS)
FIELDS = set(FLAGS+REASONS)|set("i at migration_at cycle asset pool amount principal fee back threshold ceiling".split())
sys.path.insert(0,str(HERE/"fee_room"))
from rule import measure
sys.path.pop(0)


def require(ok,why):
    if not ok:
        raise ValueError(why)


def unique(pairs):
    out = {}
    for k,v in pairs:
        require(k not in out,"duplicate field")
        out[k] = v
    return out


def seconds(t):
    require(type(t) in (int,Decimal) and 0<=t<=10**20,"invalid timestamp")
    if type(t) is Decimal:
        require(abs(t.as_tuple().exponent)<=400,"unsupported time precision")
    return Fraction(t)


def check_row(r,i):
    require(type(r) is dict and r.keys()==FIELDS,"field mismatch")
    require(type(r["i"]) is int and r["i"]==i,"order mismatch")
    require(all(type(r[k]) is bool for k in FLAGS),"invalid flag")
    require(all(type(r[k]) is int and r[k]>0 for k in ("cycle","pool","asset","principal")),"invalid label or size")
    require(type(r["fee"]) is int and r["fee"]>=0,"invalid fee")
    require(all(type(r[k]) is str for k in REASONS) and r["quote_reason"] in TAGS
            and r["macro_reason"] in VOTES and r["inferred"] in VOTES|{"bound_conversion"},
            "invalid or missing category")
    require(r["macro"]==(r["macro_reason"]=="approved"),"reason and vote disagree")
    require(r["veto"]==(not(r["rug"] and r["macro"])),"veto mismatch")
    stamp = seconds(r["at"])
    require(START<=stamp<END,"outside UTC window")
    ts = r["migration_at"]
    fresh = ts is not None and 0<=stamp-seconds(ts)<=90
    market = fresh and r["asset"]!=r["pool"] and all(r[k] for k in MARKET)
    p,f,b = r["principal"],r["fee"],r["back"]
    if r["quote"]:
        require(type(r["amount"]) is int and r["amount"]==p and
                type(b) is int and 0<min(b,p)<=max(b,p)<2**64,"inconsistent usable price")
    else:
        require(r["amount"] is None and b is None,"missing quote carries a price")
    m = measure(p,f,b)
    # Cross multiplication checks the least integer proceeds and greatest per-side charge.
    t,c = r["threshold"],r["ceiling"]
    require(type(t) is int and t==m["threshold"] and
            20*(t-1-2*f)<19*p<=20*(t-2*f),"threshold mismatch")
    require((b is None and c is None) or (b is not None and type(c) is int and c==m["ceiling"] and
            20*(b-2*(c+1))<19*p<=20*(b-2*c)),"ceiling mismatch")
    return stamp,market


def summarize(rows):
    pricing = []
    groups = defaultdict(list)
    for r in rows:
        groups[(r["principal"],r["fee"])].append(r)
    for (p,f),subset in sorted(groups.items()):
        model = measure(p,f,None)
        valid = [r for r in subset if r["quote"]]
        usable = [dict(i=r["i"],back=r["back"],ceiling=r["ceiling"],
                       observed_minus_threshold=r["back"]-r["threshold"],
                       observed_minus_neutral=r["back"]-p) for r in valid]
        pricing.append(dict(principal=p,fee_per_side=f,rows=len(subset),
                            threshold=model["threshold"],neutral_minus_threshold=model["neutral_gap"],
                            neutral_ceiling=model["neutral_ceiling"],usable=len(valid),
                            missing=len(subset)-len(valid),quoted_rows=usable))
    cross = Counter((r["macro_reason"],r["inferred"]) for r in rows)
    return dict(rows=len(rows),cycles=len({r["cycle"] for r in rows}),pools=len({r["pool"] for r in rows}),
                counts={k:dict(Counter(r[k] for r in rows)) for k in REASONS},
                differences=[dict(recorded=a,reconstructed=b,count=n)
                             for (a,b),n in sorted(cross.items()) if a!=b],
                category_matches=sum(n for (a,b),n in cross.items() if a==b),
                missing_price_reasons=dict(Counter(r["quote_reason"] for r in rows if not r["quote"])),
                threshold_met=sum(r["quote"] and r["back"]>=r["threshold"] for r in rows),
                threshold_missed=sum(r["quote"] and r["back"]<r["threshold"] for r in rows),
                ceiling_below_zero=sum(r["quote"] and r["ceiling"]<0 for r in rows),
                macro_yes=sum(r["macro"] for r in rows),vetoed=sum(r["veto"] for r in rows),
                usable=sum(r["quote"] for r in rows),exact50=sum(r["amount"]==500000 for r in rows),
                prices_by_size_and_fee=pricing)


def evaluate(raw):
    rows = json.loads(raw.decode("utf-8"),object_pairs_hook=unique,parse_float=Decimal,
                      parse_constant=lambda _: require(False,"nonfinite number"))
    require(type(rows) is list,"expected array")
    seen,labels,stamps,market = set(),set(),[],[]
    for i,r in enumerate(rows):
        stamp,ok = check_row(r,i)
        key = (r["cycle"],r["asset"])
        require(key not in seen,"duplicate asset in cycle")
        seen.add(key)
        labels.update((r["asset"],r["pool"]))
        stamps.append(stamp)
        if ok:
            market.append(r)
    require(not labels or max(labels)==len(labels),"anonymous label gap")
    ticks=sorted(set(stamps))
    left=ticks[0]-START if ticks else None
    right=END-ticks[-1] if ticks else None
    gap=max((b-a for a,b in zip(ticks,ticks[1:])),default=0) if ticks else None
    coverage=bool(ticks) and left<=90 and right<=90 and gap<=120
    val=lambda x: None if x is None else float(x)
    rug=[r for r in market if r["rug"]]
    guard=[r for r in rug if r["migration"]]
    return dict(rows_sha256=sha256(raw).hexdigest(),coverage=dict(ok=coverage,
        start_seconds=val(left),end_seconds=val(right),largest_gap_seconds=val(gap),
        reversals=sum(b<a for a,b in zip(stamps,stamps[1:]))),
        all_rows=summarize(rows),market_before_votes=summarize(market),market_rug_count=len(rug),
        market_migration_rug=summarize(guard),neutral_50c_2c=measure(500000,20000,None),
        approval_granted=False,forward_trades=0)


if __name__=="__main__":
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and
            sys.version_info[:2]==(3,12) and sys.argv[1:]==["--verify"],"Python 3.12 -B -I -S required")
    require(sha256((SAMPLE/"Plan.md").read_bytes()).hexdigest()==PLAN,"changed plan")
    path=SAMPLE/"Rows.json"
    require(path==path.resolve() and path.is_file(),"missing projection")
    result=evaluate(path.read_bytes())
    print(json.dumps(result,indent=2,sort_keys=True))
    if not result["coverage"]["ok"]:
        raise SystemExit(1)
