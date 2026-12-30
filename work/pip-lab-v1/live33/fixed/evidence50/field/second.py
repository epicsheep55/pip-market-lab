"""Independent, offline projection check. No collection or market adjudication."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path

HERE=Path(__file__).resolve().parent
RULE=HERE.parent/"protocol/accounting.py"
if sha256(RULE.read_bytes()).hexdigest()!="b13c277427fdc65104757c73e97dcca73a6952ba658a812042a06901dc569b27":
    raise ValueError("Frozen outcome definitions changed")
baseline=run_path(str(RULE))
schedule=run_path(str(HERE/"controls/adapter.py"))["schedule"]
HEAD={"method","bps","amount","event","reason"}
CLOCK=("begin_us","buy_us","sale_us","finish_us")
PAIR=HEAD|set(CLOCK)|{"batch_us","pair_us","minimum","exact_lot","checks_ok","fresh_now"}
EVENTS=baseline["FAIL"]|{"expired","timeout","pair"}


def reject(*args):
    raise ValueError("Expected integer JSON numbers")


def unique(pairs):
    result=dict(pairs)
    if len(result)!=len(pairs):
        raise ValueError("Duplicate JSON key")
    return result


def decode(raw):
    if type(raw) is not bytes:
        raise ValueError("Expected UTF-8 bytes")
    return json.loads(raw.decode("utf-8"),object_pairs_hook=unique,parse_float=reject,parse_constant=reject)


def canonical(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode("utf-8")


def decide(cycle,pos,row,obs,previous):
    if obs is None:
        return "missing","absent",previous
    if set(obs)!=(PAIR if obs.get("event")=="pair" else HEAD):
        raise ValueError("Unexpected outcome shape")
    if (type(obs["reason"]) is not str or not re.fullmatch("[a-z][a-z0-9_]{0,47}",obs["reason"]) or
        type(obs["event"]) is not str or obs["event"] not in EVENTS or type(obs["method"]) is not str or
        obs["method"] not in ("order","build") or any(type(obs[k]) is not int for k in ("amount","bps"))):
        raise ValueError("Invalid outcome header")
    header={k:obs[k] for k in HEAD if k!="reason"}
    if obs["event"]!="pair":
        return (*baseline["classify"](pos,row,header),previous)
    # Match the assigned reader before considering any apparent price.
    changed=(header["method"],header["bps"],header["amount"])!=(pos["method"],pos["bps"],row["amount"])
    if (any(type(obs[k]) is not int for k in (*CLOCK,"batch_us","pair_us","minimum"))
          or any(type(obs[k]) is not bool for k in ("exact_lot","checks_ok","fresh_now"))):
        raise ValueError("Invalid pair fields")
    begin,buy,sale,finish=(obs[k] for k in CLOCK)
    prior=previous
    previous=max(sale,previous or sale)
    if changed:
        return "failure","substitution",previous
    if not (cycle["screen_us"]<=begin<=buy<=sale<=finish<=cycle["review_us"] and
            0<=obs["pair_us"]<=obs["batch_us"]):
        return "failure","clock_order",previous
    if sale-buy<2_100_000 or obs["pair_us"]<2_100_000 or (prior is not None and buy-prior<2_100_000):
        return "failure","spacing",previous
    # Carry the stricter elapsed value into the frozen outcome classifier.
    header.update(batch_us=max(obs["batch_us"],finish-begin),
                  pair_us=max(obs["pair_us"],finish-buy),
                  review_us=cycle["review_us"]-buy,
                  **{k:obs[k] for k in ("minimum","exact_lot","checks_ok","fresh_now")})
    if (header["pair_us"]>12_000_000 or header["batch_us"]>=20_000_000 or header["review_us"]>60_000_000):
        return "late","clock",previous
    if header["pair_us"]>header["review_us"]:
        return "failure","clock_order",previous
    return (*baseline["classify"](pos,row,header),previous)


def report(envelope):
    """Positions determined before outcomes. Never substitutes another case."""
    allocated=schedule(envelope)
    rounds=[]
    prior=None
    breaches=[]
    total=Counter()
    for block in range(1,4):
        bins={}
        positions=[]
        for pos in allocated[4*block-4:4*block]:
            i=pos["position"]
            cycle=envelope["cycles"][i-1]
            counts=Counter(r["state"] for r in pos["rows"])
            positions.append(dict(position=i,arm=pos["arm"],state=pos["state"],rows=dict(counts),
                                  empty=cycle["rows"]==[],missing=cycle["rows"] is None))
            for row,raw in zip(pos["rows"],cycle["rows"] or [],strict=True):
                obs=raw["attempt"]
                if row["state"]!="assigned":
                    if obs is not None:
                        raise ValueError("Unexpected unassigned attempt")
                    continue
                if not 500000<=row["amount"]<=1000000 or row["amount"]%10000:
                    raise ValueError("Unrecognized original size")
                status,why,prior=decide(cycle,pos,row,obs,prior)
                if why in ("substitution","clock_order","spacing"):
                    breaches.append(dict(position=i,slot=row["slot"],reason=why))
                total[status]+=1
                bins.setdefault((pos["arm"],row["amount"]),[]).append(dict(
                    position=i,slot=row["slot"],status=status,reason=why,
                    first_code=obs["reason"] if obs else None,
                    gross_ratio=[obs["minimum"],row["amount"]] if status=="success" else None))
        groups=[]
        for amount in sorted({500000}|{k[1] for k in bins}):
            for arm in "AB":
                data=bins.get((arm,amount),[])
                cnt=Counter(x["status"] for x in data)
                groups.append(dict(arm=arm,amount=amount,assigned=len(data),
                    counts={k:cnt[k] for k in baseline["GROUP"]},
                    availability=[cnt["success"],len(data)] if data else None,
                    still_fresh=sum(x["reason"]=="current" for x in data),decisions=data))
        rounds.append(dict(round=block,positions=positions,groups=groups))
    return dict(scope="Neutral public reference only. Supplied validation flags are not independently authenticated.",
                rounds=rounds,breaches=breaches,unresolved_positions=[p["position"] for p in allocated if p["state"]=="unresolved"],
                assigned=sum(total.values()),market=[1,4],fresh_sales=[0,100],credit_added=0,verified_trades=0,
                market_reviewed=False,application_evidence=False,live_authority=False)


def calculate(raw):
    return dict(sha256=sha256(raw).hexdigest(),**report(decode(raw)))
