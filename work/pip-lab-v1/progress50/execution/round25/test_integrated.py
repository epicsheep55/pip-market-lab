"""Stable synthetic controls for public evidence only. No observed asset or trade."""
from hashlib import sha256
import json
from pathlib import Path
import sys
assert __debug__ and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode
assert sys.flags.isolated and sys.flags.no_site
HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import validate as v
sys.path.pop(0)
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
MINT,POOL,OTHER = ("1"*31+d for d in "234")
SPL = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"


def record(profile="screen74"):
    names = ("WHALE_TRACKER DEV_WATCHER RUG_GUARD X_SENTIMENT VOLUME_ANALYST LIQUIDITY_WARDEN "
             "TG_SCANNER MIGRATION POSITION_SIZER SNIPER_EXEC EXIT_MANAGER MACRO_CHIEF").split()
    yes = {"MIGRATION","RUG_GUARD","MACRO_CHIEF"}
    slip = 74 if profile=="screen74" else 75
    def leg(src,dst,debit,out,stamp):
        step = dict(input_mint=src,output_mint=dst,input_raw=debit,output_raw=out)
        return dict(**step,at=stamp,expires_at=None,mode="ExactIn",router="metis",
                    minimum_raw=(out*(10000-slip)+9999)//10000,slippage_bps=slip,
                    impact_pct="-0.001",steps=[dict(**step,bps=10000,label="Pump.fun Amm",pool=POOL)])
    buy = leg(USDC,MINT,500000,1000,940)
    sale = leg(MINT,USDC,buy["minimum_raw"],490000,952)
    return dict(mint=MINT,pool=POOL,token_program=SPL,quote_mint=USDC,at=1000,dex="pumpswap",
                migration_verified=True,migration_coverage=True,migration_mint=MINT,migration_pool=POOL,
                migration_source="Solana finalized · PumpSwap",migration_at=910,
                reference_only=True,entered=False,approved=False,event="skip",roster="flip12-v1",
                votes=[dict(agent=k,vote="YES" if k in yes else "NO") for k in names],vetoes=[],
                buy=buy,sale=sale,fee_status="resolved",profile=profile)


def encode(x):
    return json.dumps(x,separators=(",",":")).encode()


def run():
    checks = {}
    def probe(key, obj, expected, stage=None):
        assert key not in checks
        result=v.verify(obj if type(obj) is bytes else encode(obj))
        flags=tuple(result[k] for k in ("market_eligible","pair_consistent","target_pair"))
        assert flags==expected, (key,result)
        assert not result["execution_verified"] and not result["approval_granted"] and result["forward_trades"]==0
        assert stage in result["reasons"] if stage else not result["reasons"],key
        checks[key]=stage or "consistent"

    probe("public screen",record(),(True,True,True))
    probe("75 bps rehearsal",record("rehearsal75"),(True,True,False),"profile")
    x=record()
    probe("market evidence alone",{k:x[k] for k in v.BASE},(True,False,False),"quote_format")
    probe("anonymous scanner list",[],(False,False,False),"format")
    for field,value,stage in (("dex","raydium","migration"),("migration_pool",OTHER,"migration"),
                              ("migration_at",909.999,"migration"),("approved",True,"reference"),
                              ("reference_only",False,"reference"),("vetoes",["RUG_GUARD"],"reference")):
        x=record()
        x[field]=value
        probe(field,x,(False,True,False),stage)
    for fee in (None,"unknown",False):
        x=record()
        x["fee_status"]=fee
        probe("fee "+str(fee),x,(True,True,False),"fees")
    for side in ("buy","sale"):
        for field,value,stage in (("pool",OTHER,"continuity"),("label","unsupported","labels"),
                                  ("bps",9999,"continuity"),("input_raw",0,"amounts")):
            x=record()
            x[side]["steps"][0][field]=value
            probe(side+" step "+field,x,(True,False,False),stage)
        for field,value,stage in (("router","other","quote_format"),("mode","ExactOut","amounts"),
                                  ("input_raw",500001,"amounts"),("expires_at",1000,"time"),
                                  ("impact_pct","0.0100000001","threshold"),("slippage_bps",76,"threshold"),
                                  ("minimum_raw",0,"amounts"),("at",1001,"time")):
            x=record()
            x[side][field]=value
            probe(side+" leg "+field,x,(True,False,False),stage)
    x=record()
    x["buy"]["minimum_raw"]=x["sale"]["input_raw"]=x["sale"]["steps"][0]["input_raw"]=992
    probe("floor beyond cap",x,(True,False,False),"threshold")
    x=record()
    x["sale"]["input_raw"]=x["sale"]["steps"][0]["input_raw"]=x["buy"]["output_raw"]
    probe("expected lot replaces minimum",x,(True,False,False),"amounts")
    raw=encode(record())
    for why,data in (("invalid encoding",b"\xff"),("partial JSON",raw[:-1]),
                     ("escaped duplicate",raw.replace(b'"mode":',b'"m\\u006fde":"ExactIn","mode":',1)),
                     ("float precision",raw.replace(b'"-0.001"',b"1.00000000000000001",1)),
                     ("nonfinite",raw.replace(b'"-0.001"',b"NaN",1))):
        probe(why,data,(False,False,False),"format")
    return dict(synthetic_checks=len(checks),cases=checks,observations=0,approvals=0,forward_trades=0,
                validator_sha256=sha256((HERE/"validate.py").read_bytes()).hexdigest())


if __name__=="__main__":
    print(json.dumps(run(),indent=2))
