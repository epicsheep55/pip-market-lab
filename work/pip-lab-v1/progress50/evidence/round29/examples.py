"""Invented controls. No positive evidence seals or operational records are produced."""
from hashlib import sha256
import json


def pack(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def sample():
    rows = []
    for i, at in enumerate((140000, 195000)):
        rows.append(dict(i=i, at_ms=at, cycle=10+i, asset=2*i+1, pool=2*i+2,
                         market_ms=at-1000, migration_ms=at-2000, dex="pumpswap",
                         confirmed=True, source=True, same_mint=True, same_pool=True,
                         covered=True, votes=[dict(agent=name, vote="YES") for name in
                            ("MIGRATION", "RUG_GUARD", "MACRO_CHIEF")], veto=False))
    return dict(kind="synthetic",start_ms=130000,end_ms=199000,captured_ms=200000,
                reference_only=True,disarmed_before=True,disarmed_after=True,
                complete=True,no_rotation=True,unreadable=0,rows=rows)


def review(snapshot, review_ms, matching=None, expired=False):
    """The test supplies expected indexes. This never derives them using the checker."""
    if matching is None:
        matching = [0,1]
    first = matching[0] if matching else None
    chosen = None if expired else first
    row = {} if chosen is None else snapshot["rows"][chosen]
    return dict(kind="synthetic",snapshot_sha256=sha256(pack(snapshot)).hexdigest(),
                reviewed_ms=review_ms, count=len(snapshot["rows"]), matching=matching,
                rejected=len(snapshot["rows"])-len(matching), first=first,
                accepted_index=chosen,expired=expired,asset=row.get("asset"),pool=row.get("pool"),
                cycle=row.get("cycle"), at_ms=row.get("at_ms"))
