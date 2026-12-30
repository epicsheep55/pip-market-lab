"""Version 3 challenge. Retain the input cases and require the changed holder comparison."""
from __future__ import annotations

import asyncio
from dataclasses import replace
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bindings as b
import paired85 as p
import reserves
import revision2 as v2
import scenarios as s
import trial85 as trial
import visible85
from lab import T, require

FOLDER = "pool_proof/v3/scratch"
MANIFEST = "003cc51bb4434cd16a8d0826445d2a75e1ab27b785f15a6d6aa81f2ee2a62c62"
FEED = "2bb7f35fb5b831f20030ffee995ad48213dc210ae26d11c1603fba833e9e91bd"
BASELINE = {
    "ballot":"43fca6a7c1294c570f09bc611b93cff2c46e96c67dd7aad66ae62532a3425003",
    "reserves":"da4b97df6afc817182ac8a693e487bbf752cc7ea8db46b2fc216abc0bbfdf05c",
    "history":"c819c6e7a75c4dff62a236e6442210fd24ba855387d816b7cc0b78c705197226",
    "pairs":"2f50dfef65faa5180c8a009d6ad2d24facca8af8aaa77d5eeee987f902a247b7",
    "visible":"75badca17b0e0692a8a08178096b85ebfc09a818327af51f2c1f4859db1a7f47",
}


def original(name):
    path=HERE/("PIP85-v2-"+name+".json")
    require(b.pin(path)==BASELINE[name],"v2 evidence changed")
    old=json.loads(path.read_bytes())
    for key,digest in old["code"].items():
        require(b.pin(HERE/key)==digest,"test material changed")
    return old if name=="visible" else old["data"]


def setup():
    trial.install_import()
    q,_ = b.setup(HERE.parents[1]/FOLDER,FEED)
    return q


async def pairs(q, previous):
    # 99% is still a valid lock. A visible, unproved PumpSwap holder must now
    # withhold both comparisons, so the v2 expected 16% and 43% must change.
    profiles, changed = {}, 0
    for venue,ext in (("pumpswap",False),("pumpswap",True),("raydium",False)):
        s.bank(q,"extended" if ext else "complete")
        for quote in (q.tok.USDC,q.tok.WSOL):
            pair=str(q.mig._pump_pool(q.Pubkey.from_string(q.mint),q.Pubkey.from_string(quote))[1])
            if venue=="raydium":
                pair=s.opaque(184)
            c=replace(s.dex(q,0,"complete"),dex_id=venue,pair=pair,quote_mint=quote)
            require(not c.token_program,"candidate already supplied a program")
            label=venue+("_2022" if ext else "_spl")+"_"+("usdc" if quote==q.tok.USDC else "wsol")
            for case in p.CASES:
                old=previous["profiles"][case][label]
                expected=list(old)
                if venue=="pumpswap" and old[1:]==[16.,43.]:
                    expected=[old[0],None,None]
                for reverse in (False,True):
                    r, vault=p.row(q,c,q.program,reverse=reverse,case=case,venue=venue)
                    holders=[vault]+[dict(owner=s.opaque(35+i),address=s.opaque(55+i),pct=3) for i in range(10)]
                    body=dict(mint=c.mint,tokenProgram=q.program,topHolders=holders,markets=[r],
                              token=dict(isInitialized=True,supply=37_500_000*10**6,
                                         mintAuthority=None,freezeAuthority=None),
                              score_normalised=8,token_extensions=dict(nonTransferable=False),rugged=False,risks=[])
                    if case=="duplicate":
                        body["markets"].append({"pubkey":pair})
                    if case=="bad_program":
                        body["tokenProgram"]=s.opaque(205)
                    before=s.lab.fp(body)
                    x=q.feeds._audit(c,body,T-20)
                    actual=[x.lp_locked_pct,x.largest_pct,x.top10_pct]
                    require(before==s.lab.fp(body) and x.audit_at==T-20,"changed input or timestamp")
                    require(actual==expected,"unanticipated "+label+" "+case)
                    profiles.setdefault(case,{})[label]=actual
                    changed+=actual!=old
    result=await p.history(q)
    require(result==previous["history"],"window expiry changed")
    return dict(profiles=profiles,history=result,changed=changed,studies=2*sum(map(len,profiles.values())))


def diff(old,new):
    require(set(old)==set(new),"changed case coverage")
    gains, losses, changed = [], [], []
    for name in sorted(new):
        x,y=old[name],new[name]
        if x!=y:
            changed.append(name)
        passed=x.get("approved",x.get("qualified"))
        approved=y.get("approved",y.get("qualified"))
        if approved and not passed:
            gains.append(name)
        if passed and not approved:
            losses.append(name)
    require(not gains,"unexpected new approvals")
    return dict(gains=gains,losses=losses,changed=changed)


async def run(name):
    count=trial.verify(FOLDER,MANIFEST,FEED)
    earlier=original(name)
    load=s.lab.compile_part
    def include_holder(name,selected="",**env):
        if name=="data.feeds":
            selected+=" _holder_totals"
        return load(name,selected,**env)
    s.lab.compile_part=include_holder
    if name=="ballot":
        result=await v2.binding(setup())
        movement=diff(earlier,result)
        require(not movement["changed"],"v2 binding control changed")
    elif name=="reserves":
        result=await reserves.check(FOLDER,MANIFEST,FEED)
        movement=diff(earlier["results"],result["results"])
        require(not movement["changed"],"v2 reserve control changed")
    elif name=="pairs":
        result=await pairs(setup(),earlier)
        movement=dict(changed_rows=result["changed"])
    elif name=="history":
        v2.adjust_supply()
        result=await v2.chronology(setup())
        movement=diff(earlier["distinct_profiles"],result["distinct_profiles"])
        for k,v in result["distinct_profiles"].items():
            require(v["approved"]==(k in ("complete_flat","only_base_flat")), "earliest evidence "+k)
    elif name=="visible":
        result=await visible85.run(setup)
        movement=diff(earlier["decisions"],result["decisions"])
        old,now=earlier["observations"],result["observations"]
        require(old["raydium"]==now["raydium"],"Raydium ownership regression")
        unaffected={"proven","base_only","invisible","invisible_99","invisible_unrelated",
                    "invisible_normal_owner","unrelated_nonpool"}
        for k,actual in now["pumpswap"].items():
            before=old["pumpswap"][k]
            expected=before if k in unaffected else [before[0],None,None]
            require(actual==expected,"holder claimant "+k)
        for k,v in result["decisions"].items():
            require(v["approved"]==(k in ("proven_flat","invisible_flat","invisible_99_flat","base_only_flat")),
                    "cross-cycle disagreement "+k)
    else:
        raise ValueError("unknown probe")
    require(not s.lab.ATTEMPTS,"non-fixture input")
    for path in s.lab.PINS:
        s.lab.read(path)
    trial.verify(FOLDER,MANIFEST,FEED)
    original(name)
    return dict(study=name,v2=BASELINE[name],v3_feed=FEED,manifest=MANIFEST,manifest_entries=count,
                comparison=movement,data=result,external_calls=0,checker=b.pin(Path(__file__)))


if __name__=="__main__":
    require(len(sys.argv)==2 and sys.argv[1] in BASELINE,"one independent study per interpreter")
    print(json.dumps(asyncio.run(run(sys.argv[1])),sort_keys=True,indent=2))
