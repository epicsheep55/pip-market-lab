"""Independent bounds from anonymous counts in the three normalized files."""
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
FILES = ("dataset", "opportunity", "execution")
TARGET = date(2026, 12, 30)


def day(s):
    if type(s) is not str:
        return None
    try:
        d = date.fromisoformat(s)
    except ValueError:
        return None
    return d if d.isoformat()==s else None


def positive(s):
    return (type(s) is str and re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.[0-9]+)?",s) is not None
            and bool(set(s)-{"0","."}))


def check(teams=FILES):
    results={}
    for team in teams:
        if team not in FILES or team in results:
            raise ValueError("unexpected source")
        path=ROOT/team/"first/rows.jsonl"
        if not path.is_file():
            results[team]={"status":"absent"}
            continue
        count=dict(rows=0,known_asof=0,target_asof=0,eligible_type=0,positive_price=0,
                   positive_close=0,positive_prior=0,known_prior_asof=0,target_stock_close=0,
                   target_stock_with_prior=0,visible_candidates=0)
        digest=sha256()
        with path.open("rb") as stream:
            for line in stream:
                digest.update(line)
                r=json.loads(line)
                stamp, prev=day(r.get("asof")), day(r.get("prior_asof"))
                stock=r.get("kind") in ("common","adr","reit")
                price, prior=positive(r.get("price")),positive(r.get("prior"))
                close=price and r.get("price_kind")=="close"
                target=stamp==TARGET and stock and close
                count["rows"]+=1
                count["known_asof"]+=stamp is not None
                count["target_asof"]+=stamp==TARGET
                count["eligible_type"]+=stock
                count["positive_price"]+=price
                count["positive_close"]+=close
                count["positive_prior"]+=prior
                count["known_prior_asof"]+=prev is not None
                count["target_stock_close"]+=target
                count["target_stock_with_prior"]+=target and prior
                # Necessary conditions only. The upper bound does not assume
                # matching metadata, valid units, unique identities or peers.
                count["visible_candidates"]+=target and prior and prev is not None and 1<=(TARGET-prev).days<=7
        results[team]=dict(status="read",sha256=digest.hexdigest(),**count)
    return results


if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True,indent=2))
