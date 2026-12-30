"""Replay the original 25 permutations and independent synthetic revision controls."""
from pathlib import Path
from runpy import run_path
from contextlib import redirect_stdout
from io import StringIO
from hashlib import sha256
from itertools import combinations_with_replacement, permutations
import json

HERE=Path(__file__).resolve().parent
PIN="b04feb209cce874acb8f6328408bc478f6d8e9c89ac1229f8b2f2f512f512391"

def require(x):
    if not x:
        raise AssertionError("updated news behavior")

def scenario(mod,rv):
    # The newest tags win among consistent updates. The older conflicting
    # versions exercise a deliberately stronger, separately measured challenge.
    options=[
        (41,-10,-10,"benzinga",("AAPL",)),
        (41,-10,-10,"benzinga",("MSFT",)),
        (41,-10,-8,"benzinga",("MSFT",)),
        (41,-10,-1,"benzinga",("OTHER",)),
        (41,-10,-1,"benzinga",("AAPL","MSFT")),
        (41,-10,-1,"unverified",("AAPL",)),
        (41,-10,1,"benzinga",("MSFT",)),
        (41,-86401,-10,"benzinga",("AAPL",)),
        (42,-10,-5,"benzinga",("MSFT",)),
    ]
    groups=perms=0
    older_ties=[]
    for group in combinations_with_replacement(options,3):
        orderings=set(permutations(group))
        choices={rv["query"](mod,o) for o in orderings}
        groups+=1
        perms+=len(orderings)
        require(len(choices)==1)
        if choices!={rv["expected"](group)}:
            # Only permit the documented difference at a superseded update clock.
            require(options[0] in group and options[1] in group and (options[2] in group or options[4] in group))
            older_ties.append(group)
    require(len(older_ties)==2)
    return dict(triples=groups,permutations=perms,input_order_failures=0,
                superseded_tie_policy_differences=len(older_ties))

def display(mod):
    now=mod["count_ns"]("2026-12-30T17:00:00Z")
    ages=[]
    for lag,tag in ((89*10**9,"recent IEX"),(90*10**9,"recent IEX"),(90*10**9+1,"old"),(-1,"future")):
        row=dict(bx="V",ax="V",z="C",c=["R"],bp=10,ap=11,bs=1,t=mod["stamp"](now-lag))
        row["as"]=1
        quote=mod["parse_quotes"](dict(quotes=dict(AAPL=row)),now)
        news=mod["parse_news"](dict(news=[]),now+2*10**9)
        screen=StringIO()
        with redirect_stdout(screen):
            mod["show"](dict(quotes=quote,news=news))
        out=screen.getvalue()
        require("Assessment at quote receipt" in out and "Within 90 seconds at quote receipt" in out)
        require("Benzinga IDs in prior 24 hours" in out and "Incomplete sample" in out)
        fields=[x.split() for x in out.splitlines() if x.startswith("AAPL ")][0]
        require(" ".join(fields[4:])==tag)
        ages.append(fields[3])
    require(ages==["89.00","90.00","90.00","-"])
    return dict(receipt_label_cases=4,future_age_hidden=True,updated_for_display=False)

def check():
    news=run_path(str(HERE.parent/"news.py"))
    rv=run_path(str(HERE.parent/"revisions.py"))
    mod=news["load"](HERE/"Candidate.txt",PIN)
    controls=news["inspect"](mod)
    require(controls==dict(unattributed_counted=0,source_checks=8,time_conflict_outcomes=[[0,0,0,0]],
        tied_revision_outcomes=[[0,0,0,0]],later_revision_outcomes=[[1,0,0,1]],exact_duplicates=[1,1],
        exact_day_count=1,older_by_ns_count=1,duplicate_symbols=1,omitted=11,omission_partial=True,
        invalid_pagination_partial=True,page_limit_partial=True,valid_next_page=True,
        same_link_new_id=2,malformed_pages_rejected=5))
    pages=rv["compare"](mod)
    require(all(r["invariant"] and r["agrees"] for r in pages.values()))
    return dict(adapter_sha256=PIN,orders=0,network_calls=0,
                original_groups=len(pages),original_permutations=sum(v["orders_checked"] for v in pages.values()),
                controls=controls,combined=scenario(mod,rv),display=display(mod))

if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True))
