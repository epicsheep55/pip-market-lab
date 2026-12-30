"""2026-12-30 UTC. Reader v4. Extracted methods and synthetic controls only."""
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace as Box
import ast
import json
import runpy
import sys
import textwrap

HERE=Path(__file__).resolve().parent
V4=HERE.parents[2]/"operator/sixty/v4.py"
PIN="c649862aeb6ae6d13737f9af40f22fbd14a40ae953da05776a1c734758d9387f"
V3=runpy.run_path(str(HERE.parent/"v3/verify.py"))
V2=V3["OLD"]
PRE=V3["PRE"]
EIGHT=PRE["EIGHT"]
stamp,coarse=V3["stamp"],V3["coarse"]
N=10**9
PUB=11_250_000_000


def extract():
    raw=V4.read_bytes()
    assert sha256(raw).hexdigest()==PIN
    text=raw.decode()
    assert "after_inputs" not in text and "f.stage=clocks()" in text and "anchor=clocks()" in text
    tree=ast.parse(text)
    methods=next(n.body for n in tree.body if getattr(n,"name",None)=="Fence")
    selected=[n for n in methods if getattr(n,"name",None) in ("window","transmit")]
    selected.extend(n for n in tree.body if getattr(n,"name",None) in
                    ("need","elapsed","safe_age","is_valid"))
    assert len(selected)==6
    src="\n\n".join(ast.get_source_segment(text,n) for n in selected)
    a=text.index("        current={slot:item.guard()")
    b=text.index("        batch_open=f.open()",a)
    c=text.index("        if not self.halt",b)
    d=text.index("        if not cycle['screen_us']",c)
    return src,textwrap.dedent(text[b:c]),textwrap.dedent(text[c:d]),"async def publish():\n"+text[a:d]


def publication(source,delay,*,price_left=25_000_000,sale_left=25_000_000,
                stop=False,empty=False,post=0):
    """The earlier row has a finite life. The second row has spare time throughout."""
    ls={}
    tests={}
    current=stamp(0)
    def clock():
        return current
    calls=[]
    async def pause(value):
        nonlocal current
        assert value==.003 and not calls
        calls.append(value)
        current=stamp(PUB+delay[0],PUB+delay[1])
    def opened():
        nonlocal current
        current=(current[0]+post,current[1]+post)
        return not stop
    checks=Box(clock=clock,market=lambda *_:True,warning=lambda _:False,
               eligible=lambda *_:True,priced=lambda *_:True,clear=lambda _:True,
               reference_usdc=lambda *a,**kw:1.)
    last=coarse(stamp(N//2))
    for slot,begin in (() if empty else ((1,4*N),(2,8_500_000_000))):
        h=Box(wall=10001.,tick_ns=N,age=0,date_age=0.)
        p=Box(mint_clock=h,price_clock=h,cycle=1)
        expiry=PUB+(sale_left if slot==1 else 5*N)
        c=Box(creator="issuer",mint=f"asset{slot}",pair=f"pool{slot}",quote_mint="stable",
              migration_source="Solana finalized · PumpSwap",migration_verified=True,
              observed_at=10000.25,migration_at=10001.5,audit_at=10000.75,
              macro_at=10002.5,flow_at=10002.5,sale_at=10000+expiry/N-120)
        w=PRE["IN"]["ADAPT"](EIGHT["GUARD"]["bind"],c,p,cycle=1,base=coarse(stamp(0)),
            anchor=coarse(stamp(2*N)),stage=coarse(stamp(3*N)),rate=1.,checks=checks)
        for name,offset in (("entry",0),("entry_done",100),("sale",2250),("sale_done",2300),("finish",2350)):
            current=stamp(begin+offset*10**6)
            send=name in ("entry","sale")
            result=w.step(name,c,p,coarse(current),previous=last if send else None)
            assert result is not None
            if send:
                last=result
        q=Box(**vars(c),quote_full=True,quote_at=10000+begin/N,exit_quote_at=10002.25+begin/N)
        bound=EIGHT["BOUND"]["capture_deadline"](c,p,now=10003.,tick_ns=3*N)
        assert bound
        tests[slot]=Box(wire=w,c=c,p=p,guard=lambda:True,valid=lambda t:True,
                        bound=bound,quote=q,lot=dict(entry_bps=74,sale_bps=74),impact=dict(entry=0,sale=0),
                        review_time=(10011.,11*N),limit=10000+(PUB+(price_left if slot==1 else 5*N))/N)
        ls[slot]=dict(attempt=dict(event="pair",fresh_now=True,checks_ok=True,exact_lot=True))
    current=stamp(11*N)
    for row in tests.values():
        assert row.wire.step("review",row.c,row.p,coarse(current))
        assert row.wire.through("review",current)
    current=stamp(PUB)
    for row in tests.values():
        assert row.wire.step("publish",row.c,row.p,coarse(current)) and not row.wire.complete
    detail=[dict(position=1,slot=i,fresh_all=False) for i in tests]
    env=dict(asyncio=Box(sleep=pause),p=1,Fraction=Fraction,cycle={},tests=tests,start=ls,
             exact_clock=clock,wall=lambda:(clock()[0]/N,clock()[1]),clocks=lambda:coarse(clock()),
             f=Box(open=opened,window=lambda _:True),self=Box(details=detail,halt=False,end=lambda *_:None),
             deadline_at=EIGHT["BOUND"]["deadline_at"])
    exec(compile(source,"<v4 original publication>","exec"),env)
    EIGHT["drive"](env["publish"]())
    assert len(calls)==int(not empty)
    result=[r["fresh_all"] for r in detail]
    assert result==[item.wire.complete for item in tests.values()]
    return result


def compute():
    if not __debug__ or sys.version_info[:2]!=(3,12):
        raise ValueError("Python 3.12 with assertions required")
    source,close,stop,loop=extract()
    sends=[PRE["simulate"](source,1),PRE["simulate"](source,5),PRE["simulate"](source,5,drift_ms=0)]
    assert sends==[1,0,1]
    post=[PRE["publication"](close,d) for d in (10_000_000,250_000_000)]
    assert post==[[True,True],[False,True]] and PRE["publication"](close,0,allowed=False)==[False,False]
    assert V2["late_stop"](stop)==2
    gaps=[[V2["price"](source,w,t,earlier_by=d) for w,t in ((-999,0),(-1,0),(0,-1),(0,0),(1,1))]
          for d in (0,10_000_000)]
    assert gaps==[[0,0,0,1,1]]*2
    exact=[V3["row"](source,old_stage=True,macro=10003.,bound_wall=10005*N+800,
                   handoff=stamp(5*N+n))[0] for n in (799,800,801)]
    assert exact==[0,1,1]
    fresh={}
    for name,anchor in (("migration",True),("macro",False)):
        fresh[name]=[V3["row"](source,old_stage=True,anchor_input=anchor,macro=x)[0]
                     for x in (10003.999999,10004.,10004.0000004,10004.000001)]
        assert fresh[name]==[1,1,0,0]
    held=[False,True]
    ok=[True,True]
    ms=1_000_000
    wait={}
    for label,delay,opts,want in (
        ("positive",(3*ms,3*ms),{},ok),("inactive_tick",(3*ms,0),{},ok),
        ("time_expires",(3*ms,3*ms),dict(price_left=2*ms),held),
        ("sale_expires",(3*ms,3*ms),dict(sale_left=2*ms),held),
        ("one_clock_expires",(0,3*ms),dict(price_left=2*ms),held),
        ("scheduler_delay",(30*ms,30*ms),{},held),
        ("slow_callback",(3*ms,3*ms),dict(post=30*ms),held),
        ("stopped",(3*ms,3*ms),dict(stop=True),[False,False]),
        ("no_assignments",(3*ms,3*ms),dict(empty=True),[]),
        ("utc_backstep",(-1000,3*ms),{},[False,False]),
        ("tick_backstep",(3*ms,-1),{},[False,False])):
        wait[label]=publication(loop,delay,**opts)
        assert wait[label]==want,(label,wait[label])
    return dict(verified_utc_date="2026-12-30",sha256=PIN,synthetic=True,network_requests=0,
                preflight="pass",slow_handoffs=sends,close=post,price_gaps=gaps,
                lower_edge=exact,incoming=fresh,publication=wait)


def verify():
    observed=compute()
    assert observed==json.loads((HERE/"Result.json").read_bytes())
    return observed


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
