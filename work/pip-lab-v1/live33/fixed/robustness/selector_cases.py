"""Cross-check the revised timing source against both offline proof callbacks."""
from pathlib import Path
from dataclasses import dataclass,replace
from hashlib import sha256
from runpy import run_path
from types import SimpleNamespace
from functools import lru_cache

from final_patch import TARGET
ROOT=Path(__file__).resolve().parent
PINS={
    "routing/select_preview.py":"355f917fdd44b66b73cfe0ae8a7a100e6f8b525c90657ff5ca9410f2b6ad8c12",
    "opportunity/lead/reference_rate.py":"37c09ff4f18595e576ad2f1419bc95fb6af028cb4388d853d9a9ceeda8697db4",
}
@lru_cache(None)
def helpers():
    # Only the two pinned lab modules. No app imports or external services.
    modules=[]
    for path,expected in PINS.items():
        local=ROOT.parent/path
        assert sha256(local.read_bytes()).hexdigest()==expected,path
        modules.append(SimpleNamespace(**run_path(str(local))))
    return tuple(modules)

def simulate(stage=0, *, extra_us=0, remaining_ms=30000, target="one",
             dropped_at=None, delayed=False, wall_stalled=False, proof_clock="mint",
             migration_age_ms=1000):
    """The price and mint proofs are invented, with common epoch 1000 at scan entry."""
    h=run_path(str(ROOT/"clock_model.py"))
    select,rate=helpers()
    fn=h["run_case"]
    scope=fn.__globals__
    source_calls=scope["source_calls"]
    @dataclass(frozen=True)
    class Token(h["Candidate"]):
        token_program:str="token"
        price:float=0.5
        contract_safe:bool=True
        migration_verified:bool=True
        migration_source:str="Solana finalized · PumpSwap"
        migration_at:float=999.0
        observed_at:float=999.0
        mint_decimals:int=6
        mint_check:str="verified"
    scope["Candidate"]=Token
    guards={}
    rows={}
    logs={}
    def intercept(text,env):
        source_calls(text,env)
        execute=env["enrich_quotes"]
        loop=env["time"].monotonic.__self__
        def sample():
            return (1000. if wall_stalled else round(loop.wall(),9),round(loop.time()*1e9))
        async def wrapper(client,c,plan,**base):
            count=0
            if c.mint==target:
                c=replace(c,migration_at=round(1000-migration_age_ms/1000,6))
            book=dict(mode="live",execution="real",protective_stops_active=False,
                      reference_only=True,connected=False,armed=False,authorized=False,
                      pending=False,funded=False,positions=[],stale=[],halt_until=0)
            remaining=remaining_ms if c.mint==target else 30000
            assert proof_clock in ("price","mint")
            proof=rate.capture(c,cycle=1,slot=100,block=101,raw_usdc=1,
                price_clock=rate.Stamp(1000.,0,0,round((60000-remaining)/1000,6) if proof_clock=="price" else 0.),
                mint_clock=rate.Stamp(1000.,0,0,round((30000-remaining)/1000,6) if proof_clock=="mint" else 0.))
            assert proof is not None
            def active():
                # Delay the final scope check of exactly one callback.
                nonlocal count
                count+=1
                if c.mint==target and count==2+2*stage and stage:
                    loop.elapsed=round(loop.time()+extra_us/1e6,9)
                return not (dropped_at is not None and c.mint==target and count>=2+2*dropped_at)
            def remember(check):
                guards[c.mint]=check
            args=select.reference_options(book,c,plan.amount,mode="live",watching=True,
                disarmed=active,cycle=1,proof=proof,clock=sample,reference_usdc=rate.reference_usdc,
                eligible=lambda *_:True,priced=lambda *_:True,on_selected=remember)
            assert isinstance(args,dict) and args["preview"] and args["usdc"]==1
            result=await execute(client,c,plan,**args)
            rows[c.mint]=result
            logs[c.mint]=[count,round(loop.time()*1e6)]
            return result
        env["enrich_quotes"]=wrapper
        return env
    scope["source_calls"]=intercept
    result=fn(TARGET.read_text(encoding="utf-8"),100,residue=1 if delayed else 0)
    # Re-evaluate held results when all three tasks have completed.
    gather=max(x[1] for x in logs.values())
    now=1000. if wall_stalled else 1000+gather/1e6
    usable={name:guards[name](row,now,gather*1000) for name,row in rows.items()}
    sent=[t for symbol,_,t in result["dispatch"] if symbol==target]
    return dict(sent_ms=sent,returned=rows[target].quote_full,usable_at_gather=usable[target],
                complete=result["complete"], end_us=logs[target][1],gather_us=gather,
                guard_reads=logs[target][0])

def run():
    regular=simulate()
    paced=simulate(2,extra_us=250000)
    assert regular["complete"]==3 and regular["usable_at_gather"]
    assert regular["sent_ms"]==[0,2100] and regular["guard_reads"]==14
    assert paced["sent_ms"]==[250,2350] and paced["usable_at_gather"]
    count=0
    for clock in ("mint","price"):
        for frozen in (True,False):
            for phase,edge in ((2,0),(4,2100),(6,2200)):
                exact,late=(simulate(phase,extra_us=d,remaining_ms=edge,wall_stalled=frozen,
                                     proof_clock=clock) for d in (0,1))
                assert len(exact["sent_ms"])==min(2,phase//2)
                assert len(late["sent_ms"])==phase//2-1
                assert exact["returned"]==(phase==6)
                assert not late["returned"] and not exact["usable_at_gather"]
                count+=2
    tripped=[simulate(dropped_at=phase) for phase in range(1,7)]
    assert all(not x["returned"] for x in tripped)
    assert [len(x["sent_ms"]) for x in tripped]==[0,0,1,1,2,2]
    migration=[simulate(6,extra_us=us,migration_age_ms=87800,wall_stalled=True) for us in (0,1)]
    assert [r["returned"] for r in migration]==[True, False]
    assert not any(r["usable_at_gather"] for r in migration)
    return dict(hashes=PINS,ordinary=regular,slow=paced,mark_boundary_cases=count,
                disarm_changes=len(tripped),expired_at_gather_rejected=True,
                migration_expiry_with_stalled_wall=migration)
