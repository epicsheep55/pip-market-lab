"""Reconcile the saved anonymous audit against operator aggregates for this one window."""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import sys

assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
assert sys.version_info[:2]==(3,12)
HERE=Path(__file__).resolve().parent
SAMPLE=HERE.parents[1]/"steps"/"diagnosis"
saved=json.loads((HERE/"Result.json").read_bytes())
raw=(SAMPLE/"Rows.json").read_bytes()
assert saved["rows_sha256"]==sha256(raw).hexdigest()
rows=json.loads(raw,parse_float=Fraction)
required=("dex","confirmed","source","same_mint","same_pool","covered")
market=[r for r in rows if r["asset"]!=r["pool"] and all(r[k] for k in required) and
        r["migration_at"] is not None and 0<=r["at"]-r["migration_at"]<=90]
guard=[r for r in market if r["migration"] and r["rug"]]


def subset(group):
    return dict(rows=len(group),pools=len({r["pool"] for r in group}),
                cycles=len({r["cycle"] for r in group}),
                missing_reasons=dict(Counter(r["quote_reason"] for r in group if not r["quote"])),
                usable=sum(r["quote"] for r in group))


def recalc(group,key):
    counts=saved[key]
    assert counts["rows"]==len(group) and counts["usable"]==0 and all(
        not r["quote"] and r["amount"] is None and r["back"] is None and r["ceiling"] is None
        for r in group)
    return dict(total=len(group),by_size=dict(Counter(str(r["principal"]) for r in group)),
        macro_reasons=counts["counts"]["macro_reason"],quote_reasons=counts["counts"]["quote_reason"],
        match=counts["category_matches"],usable=0,fees_if_quoted=[],
        thresholds=sorted([[z["principal"],z["fee_per_side"],z["threshold"]]
                           for z in counts["prices_by_size_and_fee"]]),
        above_neutral=sum(r["principal"]<r["threshold"] for r in group))


all_rows=recalc(rows,"all_rows")
guard_rows=recalc(guard,"market_migration_rug")
focus=dict(all_50=subset([r for r in rows if r["principal"]==500000]),
           guard_50=subset([r for r in guard if r["principal"]==500000]),
           impact_by_size=dict(Counter(str(r["principal"]) for r in guard if r["quote_reason"]=="impact")))
operator=json.loads((SAMPLE/"Counts.json").read_bytes())
assert operator["rows"]==saved["rows_sha256"]
assert operator["all"]==all_rows and operator["guard"]==guard_rows
assert operator["market"]==len(market)==saved["market_before_votes"]["rows"]
assert operator["unique_pairs"]==len({(r["asset"],r["pool"]) for r in rows})
assert operator["coverage"]==saved["coverage"]["ok"] is True
assert operator["permission"] is False and operator["forward_trades"]==saved["forward_trades"]==0
assert operator["disarmed_checks"]==2 and operator["votes_unchanged"] is True
print(json.dumps(dict(aggregate_match=True,**focus),sort_keys=True,indent=2))
