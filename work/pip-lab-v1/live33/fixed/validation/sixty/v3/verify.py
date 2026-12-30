"""2026-12-30 UTC. Exact-clock regression with inert source excerpts only."""
from collections import Counter
from dataclasses import replace
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace as Box
import ast
import json
import math
import runpy
import sys
import textwrap

HERE=Path(__file__).resolve().parent
FIX=HERE.parents[2]
SOURCE=FIX/"operator/sixty/v3.py"
PIN="067c85ced5323182212efb10d2bcb2ea9f5020070d3544134d0c83f892552944"
OLD=runpy.run_path(str(HERE.parent/"v2check.py"))
PRE=OLD["PRE"]
EIGHT=PRE["EIGHT"]
N=10**9
UTC=10_000


def extract():
    raw=SOURCE.read_bytes()
    assert sha256(raw).hexdigest()==PIN
    text=raw.decode()
    tree=ast.parse(text)
    methods=next(n.body for n in tree.body if getattr(n,"name",None)=="Fence")
    selected=[n for n in methods if getattr(n,"name",None) in ("window","transmit")]
    selected.extend(n for n in tree.body if getattr(n,"name",None) in
                    ("need","elapsed","safe_age","is_valid","us","clocks","after_inputs"))
    assert len(selected)==9
    src="\n\n".join(ast.get_source_segment(text,n) for n in selected)
    batch=text.index("        batch_open=f.open()")
    end=text.index("        if not self.halt",batch)
    final=text.index("        if not cycle['screen_us']",end)
    assert text.count("await after_inputs(")==2
    return src,textwrap.dedent(text[batch:end]),textwrap.dedent(text[end:final])


def stamp(n,t=None):
    return UTC*N+n,n if t is None else t


def coarse(sample):
    return sample[0]//1000,sample[1]


def sample(src,values,start,later):
    now=start
    sleeps=[]
    reads=[]
    def read():
        reads.append(now)
        return now[0]
    async def pause(seconds):
        nonlocal now
        sleeps.append(seconds)
        assert sleeps==[.003]
        now=later
    env=dict(time=Box(time_ns=read,monotonic_ns=lambda:now[1]),asyncio=Box(sleep=pause),
             Fraction=Fraction,math=math)
    exec(compile(src,"<v3 inert calls>","exec"),env)
    answer=EIGHT["drive"](env["after_inputs"](iter(values)))
    assert answer==coarse(now) and len(reads)==len(sleeps)+1
    return answer,len(sleeps)


def boundary(src):
    tested=0
    for epoch in (10000,1_800_000_000):
        first=(epoch*N+800,10*N)
        later=(epoch*N+3_000_800,10*N)
        for values,pause in (([],0),([None,True,"x",float("nan"),float("inf")],0),
                             ([epoch-1,epoch],0),([epoch+.0000004],1),([epoch+.0000008],1),
                             ([epoch+.000001],0),([epoch+.000002],0),
                             ([epoch+.0000004,epoch+.000002],0)):
            result,count=sample(src,values,first,later)
            assert count==pause and result==coarse(later if pause else first)
            tested+=1
        for back in ((epoch*N-1,10*N),(epoch*N+3_000_000,10*N-1)):
            try:
                sample(src,[epoch+.0000004],first,back)
            except ValueError:
                tested+=1
            else:
                raise AssertionError("accepted recorded rollback")
    return tested


def row(src,*,macro=10004.0000004,first=stamp(4*N+800),later=stamp(4*N+3_000_800),
        handoff=stamp(5*N),sale_expiration=10050.,bound_wall=10004*N,old_stage=False,
        anchor_input=False):
    # The initial asset, proof and expiry clocks are independent of the later sample.
    e,_=EIGHT["isolated"](EIGHT["FIXTURE"]["Clock"]())
    c=e["Candidate"]("C","LAB",1.,10000.,pair="pool",dex_id="pumpswap",quote_mint="U",
        migration_verified=True,migration_mint="C",migration_pool="pool",migration_at=10001.5,
        migration_source="Solana finalized · PumpSwap",contract_safe=True,token_program="legacy",
        mint_decimals=6,mint_check="verified",creator="reported",mint_disabled=True,
        freeze_disabled=True,largest_pct=3.,top10_pct=22.,lp_locked_pct=100.,
        liquidity_usd=50_000.,age_minutes=20.,sale_at=sale_expiration-120,flow_at=10003.,seller_wallets=1,
        btc_change_pct=0.,sol_change_pct=0.,volatility_pct=4.,audit_at=10000.1,
        macro_at=macro,dev_status="history not requested")
    if anchor_input:
        c=replace(c,migration_at=macro,macro_at=10004.5)
    h=EIGHT["RATE"]["Stamp"](10001.,N,0,0.)
    proof=EIGHT["RATE"]["capture"](c,cycle=1,slot=100,block=102,raw_usdc=1,price_clock=h,mint_clock=h)
    values=(c.audit_at,c.migration_at,h.wall,h.wall) if anchor_input else (c.flow_at,c.sale_at,c.macro_at)
    selected,wait=(coarse(first),0) if old_stage else sample(src,values,first,later)
    base=coarse(stamp(0))
    anchor,stage=(selected,coarse(stamp(4_750_000_000))) if anchor_input else (coarse(stamp(2_250_000_000)),selected)
    checks=Box(market=e["market"],warning=e["warning"],eligible=e["eligible"],priced=e["priced"],
               reference_usdc=EIGHT["RATE"]["reference_usdc"],clear=lambda _:True,clock=lambda:handoff)
    wire=PRE["IN"]["ADAPT"](EIGHT["GUARD"]["bind"],c,proof,cycle=1,base=base,
        anchor=anchor,stage=stage,rate=1.,checks=checks)
    env=dict(Fraction=Fraction,exact_clock=lambda:handoff,JUP="inert",
             time=Box(time_ns=lambda:handoff[0],monotonic_ns=lambda:handoff[1]),
             httpx=Box(RequestError=ValueError,HTTPError=RuntimeError))
    exec(compile(src,"<v3 inert handoff>","exec"),env)
    env.setdefault("clocks",lambda:coarse(handoff))
    last=coarse(stamp(500_000_000))
    def start(kind,t):
        item.entry=wire.step(kind,c,proof,t,previous=last)
        return item.entry
    item=Box(c=c,position=1,slot=1,next=600000,anchor=anchor,phase=stage,start=start,wire=wire,
             bound=Box(wall=Fraction(bound_wall,N),tick=stage[1],budget=Fraction(20)))
    records=[]
    async def sink(_):
        records.append(handoff)
        return Box(headers={},status_code=204)
    f=Box(stop=False,open=lambda:True,origin=base,base=base,stage=stage,usable_ns=900*N,position=1,
          phase="pricing",last=last,last_exact=stamp(500_000_000),start_us=base[0],
          until_us=base[0]+900_000_000,clock_limit=30*N,allow=lambda *a:1,visited=set(),
          active=item,cuts=[{"position":1}],suspended=set(),sends=Counter(),requests=[],
          counters=Counter(),tally=Counter(),states=Counter(),rejects=Counter(),
          send_tries=0,backend=Box(handle_async_request=sink))
    f.window=lambda t:env["window"](f,t)
    try:
        EIGHT["drive"](env["transmit"](f,Box(url=Box(host="inert")),"entry"))
    except ValueError:
        wire.hold()
        assert f.stop and not records
    if records:
        assert f.requests[0]["send_wall_ns"]==handoff[0]
    return len(records),wait


def compute():
    if not __debug__ or sys.version_info[:2]!=(3,12):
        raise ValueError("Python 3.12 with assertions required")
    src,close,stop=extract()
    cases=boundary(src)
    partial={}
    for anchor in (False,True):
        before=row(src,old_stage=True,anchor_input=anchor)
        after=row(src,anchor_input=anchor)
        held=row(src,anchor_input=anchor,later=stamp(4*N+900))
        future=row(src,anchor_input=anchor,macro=10004.000002)
        assert (before,after,held,future)==((0,0),(1,1),(0,1),(0,0))
        partial["migration" if anchor else "macro"]=[before,after,held,future]
    exact=[row(src,handoff=stamp(5*N+n),bound_wall=10005*N+800)[0] for n in (799,800,801)]
    assert exact==[0,1,1]
    a=stamp(4*N+800,4_010_000_000)
    b=stamp(4*N+3_000_800,4_010_000_000)
    c=stamp(5*N,5_007_000_000)
    split=row(src,sale_expiration=10005.008,first=a,later=b,handoff=c)
    def cost(points):
        return sum(max(y-x for x,y in zip(p,q)) for p,q in zip(points,points[1:]))
    retained=cost([stamp(0),b,c])
    conservative=cost([stamp(0),a,b,c])
    assert split==(1,1) and retained<5_008_000_000<conservative
    return json.loads(json.dumps(dict(verified_utc_date="2026-12-30",sha256=PIN,clock_cases=cases,
                macro_migration=partial,exact_entry=exact,market_use=False,
                split_clock_ns=dict(retained=retained,all_samples=conservative,
                                    expires=5_008_000_000,observed_inert_handoffs=split[0]))))


def verify():
    actual=compute()
    assert actual==json.loads((HERE/"Result.json").read_bytes())
    return actual


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
