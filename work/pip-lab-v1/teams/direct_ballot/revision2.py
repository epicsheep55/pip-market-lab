"""PIP-85 v2. Separate rerun with the same inputs and an audit-to-history comparison."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bindings as b
import trial85 as trial
import paired85
import scenarios as s
import reserves
from lab import T, require

FOLDER = "pool_proof/v2/scratch"
MANIFEST = "a45bf0b046205933d855ea71befc3ec26c39fbe77a4f0181ba2fad3064df53c2"
FEED = "ef86188145df33d739e4d31745d6c7dcee2ac8a2594d96a9c8d1e22d3cf997b4"


def setup():
    trial.verify(FOLDER,MANIFEST,FEED)
    trial.install_import()
    q,_ = b.setup(HERE.parents[1]/FOLDER, FEED)
    return q


async def binding(q):
    original = q.feeds._audit
    observed = {}
    for kind in b.POSITIVE+b.NEGATIVE:
        snapshots=[]
        def check(c, report, at):
            if at == T-20:
                b.change(q,c,report,kind)
            value = original(c,report,at)
            if at == T-20:
                snapshots.append(value)
            return value
        q.feeds._audit = check
        r = await s.trial(q,"extended" if kind=="extended" else "complete")
        c, = snapshots
        if kind in b.POSITIVE:
            require(r["yes"]==12 and r["approved"] and r["quote_legs"]==2, "lost "+kind)
        else:
            require(not r["approved"] and r["quote_legs"]==0 and len(r["veto"])==2,"failed "+kind)
            if kind!="below_threshold":
                require(c.lp_locked_pct is c.largest_pct is c.top10_pct is None,"conflicting "+kind)
        observed[kind]=dict(yes=r["yes"],approved=r["approved"],legs=r["quote_legs"],
                            largest=c.largest_pct,top=c.top10_pct,lock=c.lp_locked_pct,veto=r["veto"])
    return observed


async def chronology(q):
    original = q.feeds._audit
    results = {}
    for extension in (False,True):
        for reverse in (False,True):
            for intervention in ("complete","both_absent","addresses_only","only_quote","details_only",
                                 "no_owner","no_detail_mint","ninety_nine","only_base","wrong_address",
                                 "no_lock","bad_base_key","wrong_quote_owner","duplicate","opposite_detail"):
                for increase in (False,True):
                    samples = {}
                    def check(c, report, at):
                        case = intervention if at==T-620 else "complete"
                        r, vault = paired85.row(q,c,q.program,reverse=reverse,case=case)
                        report["markets"] = [r]
                        if case=="duplicate":
                            report["markets"].append(dict(pubkey=c.pair))
                        if at == T-20 and increase:
                            report["topHolders"][0]["pct"] += .30
                        # The native fixture has 6m units. At 1bn supply that is 0.6%,
                        # so match the 16% synthetic share by changing both mint reports.
                        report["token"]["supply"]=37_500_000*10**6
                        report["topHolders"].insert(0,vault)
                        value = original(c,report,at)
                        require(value.audit_at==at and value.contract_safe and not c.token_program,
                                "audit sequence changed")
                        samples[at]=[value.lp_locked_pct,value.largest_pct,value.top10_pct]
                        return value
                    q.feeds._audit=check
                    outcome=await s.trial(q,"extended" if extension else "complete")
                    require(outcome["approved_migration"] and outcome["full"] and len(samples)==3,
                            "missing direct evidence")
                    entry=dict(earliest=samples[T-620],current=samples[T-20],yes=outcome["yes"],
                               approved=outcome["approved"],no=outcome["no"])
                    key=intervention+("_rise" if increase else "_flat")
                    require(results.setdefault(key,entry)==entry,"program or direction changed outcome")
    return dict(distinct_profiles=results, runs=4*len(results))


def adjust_supply():
    original=s.bank
    def bank(q,kind):
        original(q,kind)
        read=q.mig._request
        async def synthetic(*args,**kw):
            doc=await read(*args,**kw)
            values=doc["result"]["value"]
            values[0 if len(values)==1 else 4]=s.account(q.program,bytes(q.Mint(None,37_500_000*10**6,6,True,None)))
            return doc
        q.mig._request=q.checks._request=synthetic
    s.bank=bank


async def run(name):
    if name=="reserves":
        report=await reserves.check(FOLDER,MANIFEST,FEED)
    elif name=="pairs":
        report=await paired85.run(FOLDER,MANIFEST,FEED,setup=setup)
    elif name=="ballot":
        report=await binding(setup())
    elif name=="history":
        adjust_supply()
        report=await chronology(setup())
    else:
        raise ValueError("unknown probe")
    count=trial.verify(FOLDER,MANIFEST,FEED)
    require(not s.lab.ATTEMPTS,"non-fixture input")
    for path in s.lab.PINS:
        s.lab.read(path)
    return dict(study=name, data=report, external_calls=0, code={p:b.pin(HERE/p) for p in
                ("revision2.py","paired85.py","reserves.py","bindings.py","trial85.py")},
                manifest=MANIFEST,manifest_entries=count,feeds=FEED,original=b.ARCHIVE)


if __name__=="__main__":
    require(len(sys.argv)==2, "one independent study per interpreter")
    print(json.dumps(asyncio.run(run(sys.argv[1])),sort_keys=True,indent=2))
