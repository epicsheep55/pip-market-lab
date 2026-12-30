"""Read wallet-sized public market evidence from closed scanner reviews, never wallet identities."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
from pathlib import Path
import re
import sys
from collections import Counter

ROOT=Path(__file__).resolve().parent
STAGED=ROOT.parent/"pip-challenger"
LIVE=ROOT.parents[1]/"outputs"/"crypto_consensus"/"runtime"/"mainnet"
sys.path.insert(0,str(STAGED))
from core.storage import fingerprint
from core.voting_engine import tally
from core.models import AGENTS,VETOES,Candidate
from research.probe import usable,public_market,quiet

def timestamp(s):
    return dt.datetime.fromisoformat(s+'+00:00').timestamp()

def utc(t):
    return dt.datetime.fromtimestamp(t,dt.timezone.utc).isoformat(timespec='seconds')

DESIGN_START=timestamp("2026-12-24T02:30:00")
DESIGN_END=timestamp("2026-12-24T16:00:00")

GATES=VETOES | {"MIGRATION","LIQUIDITY_WARDEN","POSITION_SIZER","SNIPER_EXEC","EXIT_MANAGER"}
SLOTS={"DEV_WATCHER","X_SENTIMENT","TG_SCANNER"}

def finite(z):
    return type(z)in (int,float) and math.isfinite(z)

def addr(v):
    return type(v)is str and bool(re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{32,44}",v))

def public_label(v):
    return v if isinstance(v,str) and re.fullmatch(r"[A-Za-z0-9]{1,16}",v) else "TOKEN"

def load(p):
    return p if isinstance(p,(dict,list)) else json.loads(Path(p).read_bytes())

def save(p,data):
    with Path(p).open("x",encoding="utf-8",newline="\n")as f:
        json.dump(data,f,separators=(",",":"),allow_nan=False,ensure_ascii=True,sort_keys=True)

def can_lead(row):
    y=set(row["yes"])
    return (GATES<=y and len(y-SLOTS)>=7 and row["route_valid"]
           and not row["adverse"] and not row["approved"])

def adverse(c):
    if any(v is not None and (type(v)is not int or v!=0)for v in (c.dev_rugs,c.dev_dumps)):
        return True
    s=(c.dev_status or "").lower()
    return any(t in s for t in ("bad prior","adverse","dumping","rug linked","confirmed dump",
             "liquidity flagged","high risk","issuer sale","deployer risk","creator sale","creator sold","flagged prior"))

def public_record(r):
    if (r.get("source")!="live" or r.get("reference_only") is not False or r.get("faults")
            or type(r.get("cycle"))is not int or not finite(r.get("at"))):
        return
    v=tally(r["votes"],r.get("faults",()))
    if (v.faults or len(r["votes"])!=12 or {k["agent"]for k in r["votes"]}!=set(AGENTS)
            or v.yes!=r["yes"] or set(r["vetoes"])!=set(v.vetoes) or r["approved"]!=v.approved):
        raise ValueError("Inconsistent ballot")
    e=r["evidence"]
    if (r["evidence_hash"]!=fingerprint(e) or e["mint"]!=r["mint"] or
            e["symbol"]!=r["symbol"] or e["price"]!=r["price"]):
        raise ValueError("Inconsistent evidence")
    c=Candidate(**e)
    y=sorted(w["agent"]for w in r["votes"] if w["vote"]=="YES")
    if not all(addr(k)for k in (c.mint,c.pair)):
        raise ValueError("Bad public identity")
    times=r["at"]
    # Only market aggregates. No chat data, owner, signer, wallet, addresses of people, or text.
    raw={k:e.get(k)for k in (
         "mint","pair","dex_id","quote_mint","token_program","price","observed_at","age_minutes",
         "liquidity_usd","volume_5m","volume_1h","buys_5m","sells_5m","change_5m","change_1h",
         "mint_disabled","freeze_disabled","top10_pct","largest_pct","contract_safe","lp_locked_pct",
         "whale_net_usd","whale_wallets","whale_dominance_pct","flow_wallets","seller_wallets",
         "wash_pct","buy_share_pct","flow_at","sale_at","volume_median_5m","volume_windows",
         "dev_rugs","dev_dumps","dev_prior_launches","dev_at","migration_at","migration_verified",
         "audit_at","macro_at","sol_change_pct","btc_change_pct","volatility_pct","quote_at",
         "exit_quote_at","entry_quote_raw","tokens_quote_raw","return_quote_raw","impact_pct")}
    raw["dev_status"]=re.sub(r"[1-9A-HJ-NP-Za-km-z]{29,}","[redacted]",c.dev_status or "")[:120]
    return dict(label=public_label(c.symbol),cycle=r["cycle"],at=times,yes=y,approved=r["approved"],
            adverse=adverse(c),amount=r["plan"]["amount"],fee=r["plan"]["gas_usd"],
            route_valid=bool(usable(c,times)),**raw)

def read_range(start,end, *files):
    out={}
    skipped=Counter()
    files=files or [LIVE/('decisions'+m+'.jsonl')for m in ('.3','.2','.1','')]
    for f in files:
        if not f.is_file():
            continue
        with f.open(encoding='utf8')as source:
            for line in source:
                try:
                    r=json.loads(line)
                    if not start<=r.get("at",0)<end: continue
                    record=public_record(r)
                except (ValueError,TypeError,KeyError,ArithmeticError) as e:
                    skipped[type(e).__name__+':'+str(e)[:35]]+=1
                    continue
                if record is None:
                    skipped["reference or ineligible"]+=1
                    continue
                key=(record["cycle"],record["mint"])
                if key in out and out[key]!=record:
                    raise ValueError("Conflicting review")
                out[key]=record
    return sorted(out.values(),key=lambda r:(r["at"],r["cycle"],r["mint"])),skipped

if __name__=="__main__":
    rows,skipped=read_range(DESIGN_START,DESIGN_END)
    eligible=[r for r in rows if can_lead(r)]
    print("design",len(rows),len({r["mint"]for r in rows}),len(eligible),skipped)
    print(Counter(r["label"]for r in eligible))
    assert len(rows)>3700 and len(eligible)>10
    save(ROOT/"design.json",rows)
