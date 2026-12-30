"""Additional holder population controls for the copied PIP-85 experiment."""
from __future__ import annotations

import asyncio
from dataclasses import replace
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bindings as b
import paired85
import revision2
import scenarios as s
from lab import T, require


CASES=("proven","invisible","invisible_99","invisible_unrelated","invisible_normal_owner",
       "unrelated_pool_owner","unrelated_before_real","unrelated_after_real","owner_no_address",
       "wrong_owner_real_address","real_address_no_details","missing_owner_real_address",
       "base_no_details","details_only","quote_only","base_only","partial_visible",
       "different_program_address","unrelated_nonpool","duplicate_vault","missing_lock",
       "invalid_with_issuer_warning","small_unrelated_pool_owner")


def intervention(q,c,program,reverse,case):
    mapping = dict(base_no_details="both_absent",details_only="details_only",quote_only="only_quote",
                   base_only="only_base",partial_visible="ninety_nine",invisible_99="ninety_nine",
                   invisible="both_absent",invisible_unrelated="both_absent",invisible_normal_owner="both_absent",
                   real_address_no_details="both_absent",missing_lock="no_lock",
                   invalid_with_issuer_warning="wrong_other_mint")
    row, vault=paired85.row(q,c,program,reverse=reverse,case=mapping.get(case,"complete"),venue=c.dex_id)
    extra=dict(owner=c.pair,address=s.opaque(207),pct=16)
    proposed=[vault]
    if case in ("invisible","invisible_99"):
        proposed=[]
    elif case=="invisible_unrelated":
        proposed=[dict(extra,owner=s.opaque(206),pct=4)]
    elif case=="invisible_normal_owner":
        proposed=[dict(extra,owner=s.opaque(35),pct=.75)]
    elif case=="unrelated_pool_owner":
        proposed=[extra]
    elif case=="unrelated_before_real":
        proposed=[extra,vault]
    elif case=="unrelated_after_real":
        proposed=[vault,extra]
    elif case=="owner_no_address":
        proposed=[dict(owner=c.pair,pct=16)]
    elif case in ("wrong_owner_real_address","real_address_no_details"):
        proposed=[dict(vault,owner=s.opaque(202))]
    elif case=="missing_owner_real_address":
        del vault["owner"]
    elif case=="different_program_address":
        other=q.tok.TOKEN_PROGRAM if program==q.tok.TOKEN_2022 else q.tok.TOKEN_2022
        proposed=[dict(extra,address=str(q.ata(q.Pubkey.from_string(c.pair),q.Pubkey.from_string(c.mint),
                                               q.Pubkey.from_string(other))))]
    elif case=="unrelated_nonpool":
        proposed=[vault,dict(extra,owner=s.opaque(202),pct=4)]
    elif case=="duplicate_vault":
        proposed=[vault,vault.copy()]
    elif case=="small_unrelated_pool_owner":
        proposed=[vault,dict(extra,pct=.75)]
    return row, proposed


def parse(q):
    results={}
    for venue,ext in (("pumpswap",False),("pumpswap",True),("raydium",False)):
        s.bank(q,"extended" if ext else "complete")
        for quote in (q.tok.USDC,q.tok.WSOL):
            pair=str(q.mig._pump_pool(q.Pubkey.from_string(q.mint),q.Pubkey.from_string(quote))[1])
            if venue=="raydium":
                pair=s.opaque(184)
            c=replace(s.dex(q,0,"complete"),pair=pair,quote_mint=quote,dex_id=venue)
            require(not c.token_program,"unexpected earlier program")
            for case in CASES:
                trial=[]
                for reverse in (False,True):
                    row, extra = intervention(q,c,q.program,reverse,case)
                    ordinary=[dict(owner=s.opaque(35+i),address=s.opaque(55+i),pct=3) for i in range(10)]
                    body=dict(mint=c.mint,tokenProgram=q.program,topHolders=extra+ordinary,markets=[row],
                              token=dict(isInitialized=True,supply=37_500_000*10**6,
                                         mintAuthority=None,freezeAuthority=None),
                              score_normalised=8,token_extensions=dict(nonTransferable=False),rugged=False,risks=[])
                    incoming=c
                    if case=="invalid_with_issuer_warning":
                        body["risks"]=[{"level":"danger"}]
                        incoming=replace(c,dev_dumps=1)
                    before=s.lab.fp(body)
                    v=q.feeds._audit(incoming,body,T-20)
                    require(before==s.lab.fp(body) and v.audit_at==T-20,"lost timestamp or mutated fixture")
                    if case=="invalid_with_issuer_warning":
                        require(v.dev_dumps==1 and not v.contract_safe and q.strength.warning(v),
                                "lost warning")
                    trial.append([v.lp_locked_pct,v.largest_pct,v.top10_pct])
                require(trial[0]==trial[1],"direction mattered")
                result=results.setdefault(venue,{})
                require(result.setdefault(case,trial[0])==trial[0],"unexpected denomination or program difference")
    return results


async def integrated(q):
    original=q.feeds._audit
    results={}
    for ext in (False,True):
        for reverse in (False,True):
            for case in ("proven","invisible","invisible_99","unrelated_pool_owner","unrelated_before_real",
                         "unrelated_after_real","wrong_owner_real_address","small_unrelated_pool_owner",
                         "base_only","base_no_details","partial_visible"):
                for rise in (False,True):
                    earliest=[]
                    def audit(c, report, at):
                        kind=case if at==T-620 else "proven"
                        r, extra=intervention(q,c,q.program,reverse,kind)
                        report["markets"]=[r]
                        if at==T-20 and rise:
                            report["topHolders"][0]["pct"]+=.30
                        report["token"]["supply"]=37_500_000*10**6
                        report["topHolders"]=extra+report["topHolders"]
                        checked=original(c,report,at)
                        if at==T-620:
                            earliest.append([checked.lp_locked_pct,checked.largest_pct,checked.top10_pct])
                        return checked
                    q.feeds._audit=audit
                    r=await s.trial(q,"extended" if ext else "complete")
                    require(r["approved_migration"] and r["full"] and len(earliest)==1,"lost market")
                    key=case+("_rise" if rise else "_flat")
                    value=dict(earliest=earliest[0],yes=r["yes"],approved=r["approved"],no=r["no"])
                    require(results.setdefault(key,value)==value,"direction or program changed outcome")
    return results


async def run(setup=revision2.setup):
    q=setup()
    revision2.adjust_supply()
    pairs=parse(q)
    decisions=await integrated(q)
    require(not s.lab.ATTEMPTS,"forbidden calls")
    for name in s.lab.PINS:
        s.lab.read(name)
    return dict(source=s.lab.PINS["data/feeds.py"],original=b.ARCHIVE,
                code={p:b.pin(HERE/p) for p in ("visible85.py","revision2.py","paired85.py")},
                parser_runs=12*len(CASES),observations=pairs,history_runs=len(decisions)*4,
                decisions=decisions,external_calls=0)


if __name__=="__main__":
    print(json.dumps(asyncio.run(run()),sort_keys=True,indent=2))
