"""Reconcile only the twelve sealed public summaries and the public collector text."""
import ast
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]/"operator"
SEAL = "0f90a7c715718a6b74e7d71fe4a171ef287d6c76d54df65edea75eb1f7e9c4ca"


def overlaps(n, checks, votes):
    # Anonymous totals admit every permutation of a vote column among n rows.
    slots = set(range(checks))
    possible = {len(slots.intersection(yes)) for yes in combinations(range(n),votes)}
    assert possible == set(range(max(0,checks+votes-n),min(checks,votes)+1))
    return min(possible),max(possible)


def check():
    text = (ROOT/"observe.py").read_bytes()
    assert sha256(text).hexdigest() == "acdcd85f273ebdaa0564c100736c4eb4d831011ae4a65ab0c88d89d45b9ce14d"
    observer = ast.unparse(ast.parse(text))
    for anchor in ("at=s['at']","now_ms=math.ceil(t * 1000)","reports=reported",
                   "requested=m['requested']","complete=m['complete']",
                   "result['matched'] += 1","result[key] += int(v.get(key) == 'YES')"):
        assert anchor in observer, anchor
    seal = sha256()
    counts, labels, reports = Counter(),Counter(),Counter()
    checked,omitted,published,read = [],[],[],[]
    bounds = {role:[0,0] for role in ("MIGRATION","RUG_GUARD","MACRO_CHIEF")}
    for i in range(17738,17750):
        raw = (ROOT/"screens"/f"{i}.json").read_bytes()
        seal.update(sha256(raw).digest())
        r = json.loads(raw,parse_float=Decimal)
        assert r["cycle"] == i
        c,v = r["counts"],r["row_counts"]
        n,q,k = c["candidates"],c["requested"],c["complete"]
        assert type(n) is int and 0<n<=3
        assert n == q+r["skipped"] == c["reports"]+c["omissions"]
        assert q == k+r["failed"] and k == c["fresh_until_ms"] == 0
        assert c["workers"] == 12 and v["ballots"] == 12*n
        assert n == v["matched"] == v["reference"] == sum(r["label_totals"].values())
        assert r["projected"] is True and not v.get("unmatched",0)
        assert not c["risk_outage"] and c["holds"] == 0
        assert not r["technical_pass"] and r["quote_health"] is False
        assert v["approved"] == v["entered"] == 0
        assert "run_id" not in r
        if q:
            checked.append(i)
            assert c["reports"] == n
        if c["omissions"]:
            omitted.append(i)
            assert q==0
        counts.update(dict(reference=n,checks=q,skips=r["skipped"],failed=r["failed"],
                           complete=k,ballots=v["ballots"],reported=c["reports"],
                           omitted=c["omissions"],technical_pass=int(r["technical_pass"]),
                           approved=v["approved"],entered=v["entered"]))
        for role,total in bounds.items():
            reports[role] += v[role]
            low,high = overlaps(n,q,v[role])
            total[0] += low
            total[1] += high
        assert v["RUG_GUARD"] == q
        labels.update(r["label_totals"])
        published.append(r["at"])
        read.append(Decimal(c["now_ms"])/1000)
        assert published[-1] <= read[-1]
        if len(read)>1:
            assert read[-2] < published[-1]
    assert seal.hexdigest()==SEAL
    assert checked == [17742,17744,17745,17746,17747,17748,17749]
    assert omitted == [17743]
    assert counts == dict(reference=31,checks=9,skips=22,failed=9,complete=0,
                          ballots=372,reported=30,omitted=1,technical_pass=0,approved=0,entered=0)
    assert labels["safety"] == 21 and labels["recency"] == 1
    assert reports == dict(MIGRATION=28,RUG_GUARD=9,MACRO_CHIEF=0)
    assert bounds == {"MIGRATION":[6,9],"RUG_GUARD":[2,9],"MACRO_CHIEF":[0,0]}
    gaps = [b-a for a,b in zip(published,published[1:])]
    return dict(sealed_ordered_digest=SEAL,cycles=12,counts=dict(counts),checked_cycles=checked,
                omission_cycles=omitted,safety_labels=labels["safety"],recency_labels=labels["recency"],
                affirmative_counts=dict(reports),possible_checked_and_affirmative=bounds,
                publication_span_s=str(published[-1]-published[0]),
                consecutive_publication_gap_s=[str(min(gaps)),str(max(gaps))],
                expiry_testable=False,run_continuity_independently_verifiable=False,
                limit="Capture order and cycle totals only. No row order, unique assets, HTTP call counts or causal sequence.")


if __name__ == "__main__":
    print(json.dumps(check(),sort_keys=True))
