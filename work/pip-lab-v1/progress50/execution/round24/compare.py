"""Compare previously saved independent counts with the operator's anonymous results."""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import sys

assert __debug__ and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode
HERE = Path(__file__).resolve().parent
SAMPLE = HERE.parents[1]/"steps"/"sample"
independent = json.loads((HERE/"Result.json").read_bytes())
raw = (SAMPLE/"Rows.json").read_bytes()
assert sha256(raw).hexdigest()==independent["rows_sha256"]
rows = json.loads(raw,parse_float=Fraction)
flags = ("dex","confirmed","source","same_mint","same_pool","covered")
market = [r for r in rows if r["asset"]!=r["pool"] and all(r[k] for k in flags)
          and r["migration_at"] is not None and 0<=r["at"]-r["migration_at"]<=90]
assert all(r["veto"]==(not (r["rug"] and r["macro"])) for r in rows)
assert len(rows)==independent["count"] and len(market)==independent["mature"]
assert len({r["pool"] for r in market})==independent["mature_distinct_pools"]
assert independent["coverage"]["ok"]


def breakdown(group):
    order = ("migration","rug","macro")
    votes = Counter("".join("Y" if r[key] else "N" for key in order) for r in group)
    return dict(rows=len(group),pools=len({r["pool"] for r in group}),
                cycles=len({r["cycle"] for r in group}),migration_rug_macro=dict(votes),
                usable=sum(r["quote"] for r in group),
                usable_exact50=sum(r["quote"] and r["amount"]==500000 for r in group))


summary = dict(all_observations=breakdown(rows),market_matches=breakdown(market))
operator = json.loads((SAMPLE/"Findings.json").read_bytes())
for expected,actual in (("rows_sha256","rows"),("count","observations"),
                        ("mature","eligible_at_review"),("rejected","rejected"),
                        ("first","selected"),("qualifying","qualifying"),
                        ("exact50","exact50"),("forward_trades","fresh_trades")):
    assert independent[expected]==operator[actual],actual
assert bool(independent["chosen_exact50"])==operator["selected_exact50"]
assert (operator["disarmed_before"] and operator["disarmed_after"] and operator["reference_only"]
        and operator["no_rotation_during_read"] and operator["raw_validated"]==len(rows)
        and operator["unreadable"]==0 and not operator["route_verified"] and not operator["costs_verified"])
print(json.dumps(summary,sort_keys=True,indent=2))
