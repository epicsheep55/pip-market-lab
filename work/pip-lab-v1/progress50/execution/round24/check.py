"""Offline reader of the one anonymous projection. No scanner or wallet interface."""
from datetime import datetime, timezone
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SAMPLE = HERE.parents[1]/"steps"/"sample"
PLAN = "6dbead99aa0e0df5f9c16a7c7f7ac54eafaf6a28fa264e61bc4ee2e31d697135"
START = int(datetime(2026,12,29,22,22,tzinfo=timezone.utc).timestamp())
END = START+420
MARKET = ("dex","confirmed","source","same_mint","same_pool","covered")
VOTES = ("migration","rug","macro")
BOOL = MARKET+VOTES+("veto","quote")
FIELDS = set(BOOL)|{"i","at","migration_at","cycle","asset","pool","amount"}


def require(test, why):
    if not test:
        raise ValueError(why)


def unique(pairs):
    row = {}
    for name,value in pairs:
        require(name not in row,"duplicate JSON field")
        row[name] = value
    return row


def bad_constant(_):
    raise ValueError("invalid JSON number")


def seconds(x):
    require(type(x) in (int,Decimal) and 0<=x<=10**20,"bad timestamp")
    if type(x) is Decimal:
        require(abs(x.as_tuple().exponent)<=400,"invalid UNIX float exponent")
    return Fraction(x)


def evaluate(raw):
    rows = json.loads(raw.decode("utf-8"),object_pairs_hook=unique,
                      parse_float=Decimal,parse_constant=bad_constant)
    require(type(rows) is list,"expected a list")
    identities, labels, pairs, pools = set(),set(),set(),set()
    times, eligible, exact = [],[],[]
    vetoes = mature = quoted = mature_vetoes = 0
    for i,r in enumerate(rows):
        require(type(r) is dict and set(r)==FIELDS,"invalid projection fields")
        require(type(r["i"]) is int and r["i"]==i,"source order mismatch")
        require(all(type(r[k]) is bool for k in BOOL),"invalid flag")
        require(all(type(r[k]) is int and r[k]>0 for k in ("cycle","asset","pool")),"invalid label")
        asset,pool = r["asset"],r["pool"]
        key = (asset,r["cycle"])
        require(key not in identities,"duplicate asset in cycle")
        identities.add(key)
        labels.update((asset,pool))
        at = seconds(r["at"])
        require(START<=at<END,"outside half-open UTC window")
        times.append(at)
        amount = r["amount"]
        require((type(amount) is int and 1<=amount<=1_000_000) if r["quote"]
                else amount is None,"quote and amount disagree")
        vetoes += r["veto"]
        stamp = r["migration_at"]
        fresh = stamp is not None and 0<=at-seconds(stamp)<=90
        if not (asset!=pool and fresh and all(r[k] for k in MARKET)):
            continue
        mature += 1
        pools.add(pool)
        pairs.add((asset,pool))
        mature_vetoes += r["veto"]
        if r["veto"] or not all(r[k] for k in VOTES):
            continue
        eligible.append(i)
        quoted += r["quote"]
        if r["quote"] and amount==500_000:
            exact.append(i)

    require(not labels or max(labels)==len(labels),"anonymous label gap")
    # Sort only the time values for the coverage test. Selection stays in file order.
    ticks = sorted(set(times))
    left = ticks[0]-START if ticks else None
    right = END-ticks[-1] if ticks else None
    gap = max((b-a for a,b in zip(ticks,ticks[1:])),default=Fraction(0)) if ticks else None
    covered = bool(ticks) and left<=90 and right<=90 and gap<=120
    first = eligible[0] if covered and eligible else None
    display = lambda n: None if n is None else float(n)
    return dict(count=len(rows),mature=mature,mature_distinct_pools=len(pools),
                mature_distinct_pairs=len(pairs),vetoes=vetoes,mature_vetoes=mature_vetoes,
                rejected=len(rows)-len(eligible),failed_market=len(rows)-mature,
                failed_votes_or_veto=mature-len(eligible),
                qualifying=eligible,qualifying_count=len(eligible),qualifying_quoted=quoted,
                exact50=exact,exact50_count=len(exact),first=first,
                chosen_exact50=(first in exact if first is not None else None),
                coverage=dict(ok=covered,start_gap_seconds=display(left),end_gap_seconds=display(right),
                              max_gap_seconds=display(gap),distinct_timestamps=len(ticks),
                              time_reversals=sum(b<a for a,b in zip(times,times[1:]))),
                outcome=("missing coverage" if not covered else
                         "market example" if first is not None else "no match"),
                approval_granted=False,forward_trades=0)


def read_projection():
    require(sha256((SAMPLE/"Plan.md").read_bytes()).hexdigest()==PLAN,"plan changed")
    f = SAMPLE/"Rows.json"
    require(f.resolve()==f and f.is_file(),"projection unavailable")
    raw = f.read_bytes()
    return dict(rows_sha256=sha256(raw).hexdigest(),**evaluate(raw))


if __name__=="__main__":
    require(sys.argv[1:]==["--verify"] and sys.version_info[:2]==(3,12) and
            sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,
            "use Python 3.12 -B -I -S check.py --verify")
    try:
        print(json.dumps(read_projection(),indent=2))
    except (ValueError,ArithmeticError,OSError,RecursionError):
        print(json.dumps(dict(outcome="missing or invalid evidence",first=None,
                              approval_granted=False,forward_trades=0)))
        raise SystemExit(1)
