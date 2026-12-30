"""Probe both reserve identities with genuine synthetic PDA/ATA derivations and current-clock history."""
from __future__ import annotations
import asyncio
from collections import Counter
from dataclasses import replace
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bindings as b
import scenarios as s
import trial85 as trial
from lab import T, require

CASES = ("complete", "both_absent", "only_base", "only_quote", "addresses_only", "details_only",
         "no_owner", "no_detail_mint", "wrong_owner", "wrong_quote_owner", "wrong_address",
         "wrong_quote_address", "bad_base_key", "bad_quote_key", "base_wrong_program",
         "quote_wrong_program", "both_same", "opposite_detail", "wrong_other_mint", "no_lock",
         "ninety_nine", "missing_locked_usd", "null_details", "duplicate", "bad_program")


def row(q, c, program, *, reverse=False, case="complete", venue="pumpswap"):
    pool = q.Pubkey.from_string(c.pair)
    left = q.Pubkey.from_string(c.mint)
    right = q.Pubkey.from_string(c.quote_mint)
    if venue == "pumpswap":
        a = str(q.ata(pool,left,q.Pubkey.from_string(program)))
        z = str(q.ata(pool,right,q.Pubkey.from_string(q.tok.TOKEN_PROGRAM)))
        owner = c.pair
        if c.quote_mint == q.tok.USDC:
            require((c.pair,program) == (q.pool,q.program), "synthetic bank mismatch")
    else:
        a, z, owner = s.opaque(188),s.opaque(189),s.opaque(190)
    require(len({a,z,c.pair,c.mint,c.quote_mint})==5,"base identities")
    malformed = "2"*32
    require(not q.checks.mint_address(malformed),"bad test input")
    other_program = q.tok.TOKEN_PROGRAM if program == q.tok.TOKEN_2022 else q.tok.TOKEN_2022
    if case == "base_wrong_program":
        a = str(q.ata(pool,left,q.Pubkey.from_string(other_program)))
    if case == "quote_wrong_program":
        z = str(q.ata(pool,right,q.Pubkey.from_string(q.tok.TOKEN_2022)))
    a = {"bad_base_key":malformed,"wrong_address":s.opaque(194)}.get(case,a)
    z = {"bad_quote_key":malformed,"wrong_quote_address":s.opaque(195),"both_same":a}.get(case,z)
    bside, qside = ("B","A") if reverse else ("A","B")
    r = dict(pubkey=c.pair, lp=dict(lpLockedPct=100,lpLockedUSD=120000,lpUnlocked=0))
    for side, asset, address in ((bside,c.mint,a),(qside,c.quote_mint,z)):
        r["mint"+side] = asset
        if (case=="both_absent" or case=="only_base" and side==qside
                or case=="only_quote" and side==bside):
            continue
        base = "liquidity"+side
        if case!="details_only":
            r[base]=address
        if case!="addresses_only":
            value = dict(owner=owner,mint=asset)
            if case=="no_owner":
                value.pop("owner")
            if case=="no_detail_mint":
                value.pop("mint")
            if case=="opposite_detail":
                value["mint"]=c.mint if side==qside else c.quote_mint
            if case=="wrong_owner" and side==bside or case=="wrong_quote_owner" and side==qside:
                value["owner"] = s.opaque(196)
            r[base+"Account"]=None if case=="null_details" else value
    if case=="ninety_nine":
        r["lp"].update(lpLockedPct=99, lpUnlocked=100)
    if case=="no_lock":
        del r["lp"]
    if case=="missing_locked_usd":
        del r["lp"]["lpLockedUSD"]
    if case=="wrong_other_mint":
        r["mint"+qside] = s.opaque(201)
    return r,dict(owner=owner,address=a,pct=16)


async def exercise(q):
    by_case = {}
    for venue,ext in (("pumpswap",False),("pumpswap",True),("raydium",False)):
        s.bank(q,"extended" if ext else "complete")
        for quote in (q.tok.USDC,q.tok.WSOL):
            target = q.Pubkey.from_string(q.mint)
            pair = str(q.mig._pump_pool(target,q.Pubkey.from_string(quote))[1]) if venue=="pumpswap" else s.opaque(184)
            # At the point where the vendor report arrives, the public DEX row has no mint program yet.
            c = replace(s.dex(q,0,"complete"),dex_id=venue,pair=pair,quote_mint=quote)
            require(not c.token_program,"unexpected earlier program")
            for case in CASES:
                observed=[]
                for reverse in (False,True):
                    r, vault = row(q,c,q.program,reverse=reverse,case=case,venue=venue)
                    holders=[vault]+[dict(owner=s.opaque(35+i),address=s.opaque(55+i),pct=3) for i in range(10)]
                    body=dict(mint=c.mint,tokenProgram=q.program,topHolders=holders,markets=[r],
                              token=dict(isInitialized=True,supply=37_500_000*10**6,
                                         mintAuthority=None,freezeAuthority=None),
                              score_normalised=8,token_extensions=dict(nonTransferable=False),rugged=False,risks=[])
                    if case=="duplicate":
                        body["markets"].append({"pubkey":pair})
                    if case=="bad_program":
                        body["tokenProgram"] = s.opaque(205)
                    prior = s.lab.fp(body)
                    result = q.feeds._audit(c,body,T-20)
                    require(prior==s.lab.fp(body),"vendor report mutated")
                    key=(result.lp_locked_pct,result.largest_pct,result.top10_pct)
                    require(key[1:] in ((16.,43.),(3.,30.),(None,None)),"unexpected concentration")
                    if case=="complete":
                        require(key==((100.,3.,30.) if venue=="pumpswap" else (100.,16.,43.)),
                                "valid "+venue+" lost")
                    if case=="ninety_nine":
                        require(key==(99.,16.,43.),"partial lock behavior changed")
                    observed.append(key)
                require(observed[0]==observed[1], "direction changes outcome "+case)
                label=venue+("_2022" if ext else "_spl")+"_"+("usdc" if quote==q.tok.USDC else "wsol")
                by_case.setdefault(case,{})[label]=observed[0]
    return by_case


async def history(q):
    origin = q.feeds._audit
    evaluate = q.engine.evaluate
    snapshots = []
    def actual(c, report, at):
        report["markets"][0] = row(q,c,q.program)[0]
        return origin(c,report,at)
    async def capture(c,book,now,*,market):
        if now==T:
            snapshots.append((c,book,market))
        return await evaluate(c,book,now,market=market)
    q.feeds._audit=actual
    q.engine.evaluate=capture
    control = await s.trial(q,"complete")
    require(control["approved"] and control["yes"]==12,"unsupported clean control")
    c, book, h = snapshots[0]
    out={}
    for gap, missing in ((3600,True),(3601,True),(3600,False)):
        # Adjacent ages around the inclusive 3,600-second boundary. Keep three complete points.
        additional = replace(c, observed_at=c.observed_at-gap, audit_at=c.audit_at-gap, price=.0098,
                             lp_locked_pct=None, largest_pct=None if missing else c.largest_pct,
                             top10_pct=None if missing else c.top10_pct)
        point=q.strength.point(additional,1,h.current.at-gap)
        previous=tuple(replace(x,cycle=x.cycle+1) for x in h.previous)
        if gap<=3600:
            previous=(point,)+previous
        history=replace(h,current=replace(h.current,cycle=4),previous=previous)
        d,_=await evaluate(c,book,T,market=history)
        require(not d.faults and d.approved==(not missing or gap>3600),"unexpected boundary")
        label=("missing" if missing else "stored_numbers")+"_"+str(gap)
        out[label]=dict(yes=d.yes,approved=d.approved,no=[v["agent"] for v in d.votes if v["vote"]=="NO"])
    return out


async def run(folder=trial.FOLDER, manifest=trial.MANIFEST, feed=trial.FEED, setup=None):
    if setup is None:
        trial.verify(folder, manifest, feed)
        trial.install_import()
        q,_ = b.setup(HERE.parents[1]/folder,feed)
    else:
        q = setup()
    results=await exercise(q)
    checks=await history(q)
    require(not s.lab.ATTEMPTS,"external access")
    for path in s.lab.PINS:
        s.lab.read(path)
    return dict(manifest=manifest, feeds=s.lab.PINS["data/feeds.py"],studies=2*sum(map(len,results.values())),
                outcomes="lock percentage, largest percentage, top ten percentage",
                profiles=results,history=checks,external_calls=0,
                code={p:b.pin(HERE/p) for p in ("paired85.py","trial85.py","bindings.py")},original=b.ARCHIVE)


if __name__=="__main__":
    print(json.dumps(asyncio.run(run()),indent=2,sort_keys=True))
