"""PIP-85 final direct USDC ballots with current and earlier holder contradictions."""
from __future__ import annotations

import asyncio
from dataclasses import replace
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import bindings as b
import scenarios as s
import paired85
import revision2
import revision3
import revision4
import trial85
from lab import T,require

POS=("full","omit_address","same_owner","no_visible_vault","ordinary_without_mint")
NEG=("quote_reserve","quote_reserve_no_address_in_market","pool_account","base_mint",
     "quote_mint","malformed_owner","malformed_address","null_owner","absent_owner",
     "null_address","array_address","wrong_mint","null_mint","wrong_vault_mint",
     "duplicate_address","second_pool_owner","base_reserve_other_owner")


def setup(version):
    v=revision3 if version=="v3" else revision4
    trial85.verify(v.FOLDER,v.MANIFEST,v.FEED)
    trial85.install_import()
    q,_=b.setup(HERE.parents[1]/v.FOLDER,v.FEED,extras="_holder_totals")
    # Public parseable placeholders. The owners of ordinary token accounts are
    # distinct synthetic on-curve public points. No key pairs or signers exist.
    q.holders=[s.opaque(i) for i in range(42,144) if q.Pubkey.from_string(s.opaque(i)).is_on_curve()][:11]
    require(len(set(q.holders))==11 and all(q.checks.mint_address(k) for k in q.holders),"owner control")
    require(all(q.checks.mint_address(s.opaque(i)) for i in range(1,210)),"earlier placeholder")
    require(not q.checks.mint_address("2"*32),"malformed control")
    revision2.adjust_supply()
    q.program_bases={}
    return q,v


def market(q,c,reverse):
    cache=q.program_bases
    key=(c.pair,c.mint,c.quote_mint,q.program)
    if key not in cache:
        program=q.Pubkey.from_string(q.program)
        mint=q.Pubkey.from_string(c.mint)
        pool=q.Pubkey.from_string(c.pair)
        base=str(q.ata(pool,mint,program))
        quote=str(q.ata(pool,q.Pubkey.from_string(c.quote_mint)))
        ordinary=[str(q.ata(q.Pubkey.from_string(o),mint,program)) for o in q.holders]
        names=[base,quote,c.pair,c.mint,c.quote_mint,*ordinary,*q.holders,s.opaque(211)]
        require(len(names)==len(set(names)) and all(q.checks.mint_address(k) for k in names),
                "aliased synthetic input")
        cache[key]=(base,quote,ordinary)
    base,quote,ordinary=cache[key]
    market, vault=paired85.row(q,c,q.program,reverse=reverse)
    require(vault["address"]==base and quote in (market["liquidityA"],market["liquidityB"]),
            "reserve did not match independently checked public point")
    vault["mint"]=c.mint
    rows=[dict(owner=o,address=a,mint=c.mint,pct=3) for o,a in zip(q.holders[:10],ordinary[:10],strict=True)]
    extra=dict(owner=q.holders[-1],address=ordinary[-1],mint=c.mint,pct=.75)
    return market, vault, rows, extra, quote


def perturb(q,c,report,at,reverse,case,stage):
    r,vault,holders,extra,quote=market(q,c,reverse)
    report["token"]["supply"]=37_500_000*10**6
    if stage=="earlier" and at==T-20:
        holders[0]["pct"]+=.30
    problem=case if stage=="control" or at==T-(620 if stage=="earlier" else 20) else "full"
    if problem=="omit_address":
        for h in holders:
            h.pop("address")
    elif problem=="same_owner":
        holders.append(dict(extra,owner=holders[0]["owner"],address=s.opaque(211)))
    elif problem=="ordinary_without_mint":
        for h in holders:
            h.pop("mint")
    elif problem=="no_visible_vault":
        vault=None
        for k in list(r):
            if k.startswith("liquidity"):
                r.pop(k)
    elif problem=="wrong_vault_mint":
        vault["mint"]=c.quote_mint
    elif problem!="full":
        if stage=="earlier":
            extra["pct"]=16
        if problem in ("quote_reserve","quote_reserve_no_address_in_market"):
            extra["address"]=quote
            if problem.endswith("_in_market"):
                r.pop("liquidityA" if reverse else "liquidityB")
        elif problem in ("pool_account","base_mint","quote_mint"):
            extra["address"]={"pool_account":c.pair,"base_mint":c.mint,"quote_mint":c.quote_mint}[problem]
        elif problem in ("malformed_owner","malformed_address"):
            extra[problem.split("_")[1]]="2"*32
        elif problem=="absent_owner":
            extra.pop("owner")
        elif problem.startswith("null_"):
            extra[problem.split("_")[1]]=None
        elif problem=="array_address":
            extra["address"]=[extra["address"]]
        elif problem=="wrong_mint":
            extra["mint"]=c.quote_mint
        elif problem=="duplicate_address":
            extra["address"]=holders[0]["address"]
        elif problem=="second_pool_owner":
            extra["owner"]=c.pair
        elif problem=="base_reserve_other_owner":
            extra["address"]=vault["address"]
            vault=None
        else:
            raise AssertionError("unknown case")
        holders.append(extra)
    report["markets"]=[r]
    report["topHolders"]=([vault] if vault else [])+holders


async def run(version):
    q,v=setup(version)
    audit=q.feeds._audit
    data={}
    for program in ("complete","extended"):
        for reverse in (False,True):
            for stage,cases in (("control",POS),("now",NEG),("earlier",NEG)):
                for case in cases:
                    collected={}
                    def fixture(c,report,at):
                        require(not c.token_program,"expected a DEX candidate")
                        perturb(q,c,report,at,reverse,case,stage)
                        before=s.lab.fp(report)
                        x=audit(c,report,at)
                        require(before==s.lab.fp(report) and x.audit_at==at and x.contract_safe
                                and x.lp_locked_pct==100,"unexpected non-holder alteration")
                        collected[at]=(x.largest_pct,x.top10_pct)
                        return x
                    q.feeds._audit=fixture
                    r=await s.trial(q,program)
                    require(r["approved_migration"] and len(collected)==3,"incomplete chronology")
                    tested=collected[T-(620 if stage=="earlier" else 20)]
                    value=dict(yes=r["yes"],approved=r["approved"],no=r["no"],veto=r["veto"],
                               quote_legs=r["quote_legs"],largest=tested[0],top_ten=tested[1])
                    observed=data.setdefault(stage,{})
                    require(observed.setdefault(case,value)==value,"order or program disparity")
                    if stage=="control":
                        expected=(3.75,30.75) if case=="same_owner" else (3.,30.)
                        require(r["approved"] and r["yes"]==12 and tested==expected,"invalid positive "+case)
                    elif version=="v4":
                        require(tested==(None,None) and not r["approved"],"unsupported result "+case)
                        if stage=="earlier":
                            require(r["yes"]==11 and r["no"]==["DEV_WATCHER"],"missing trend "+case)
                        else:
                            require(r["yes"]==6 and not r["quote_legs"] and len(r["veto"])==2,
                                    "current control "+case)
    counts={k:dict(total=4*len(cases),approved=4*sum(x["approved"] for x in cases.values()))
            for k,cases in data.items()}
    trial85.verify(v.FOLDER,v.MANIFEST,v.FEED)
    for path in s.lab.PINS:
        s.lab.read(path)
    require(not s.lab.ATTEMPTS,"non-fixture interaction")
    return dict(version=version,manifest=v.MANIFEST,source=v.FEED,tests=counts,
                results=data,synthetic_owner_controls=11,external_calls=0,
                code={p:b.pin(HERE/p) for p in ("claims85.py","revision2.py","revision3.py","revision4.py",
                                                "trial85.py","bindings.py","paired85.py")},original=b.ARCHIVE)


if __name__=="__main__":
    require(sys.argv[1:] in (["v3"],["v4"]),"choose the third or fourth copy")
    print(json.dumps(asyncio.run(run(sys.argv[1])),sort_keys=True,indent=2))
