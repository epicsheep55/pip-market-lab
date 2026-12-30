"""Read only selected definitions from the operator's fixed second reader."""
import ast
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import runpy
import textwrap
from types import SimpleNamespace as Box

HERE=Path(__file__).resolve().parent
V2=HERE.parents[1]/"operator/sixty/v2.py"
DIGEST="baa64d108cb3e6fa7fdfafcc2600b6472b0a5220e604c81442e609b1e30f73f6"
PRE=runpy.run_path(str(HERE/"handoff.py"))
N=10**9
GAP=2_125_000_000


def reader():
    raw=V2.read_bytes()
    assert sha256(raw).hexdigest()==DIGEST
    text=raw.decode()
    tree=ast.parse(text)
    target=next(n for n in tree.body if getattr(n,"name",None)=="Fence")
    parts=[n for n in target.body if getattr(n,"name",None) in ("window","transmit")]
    parts.extend(n for n in tree.body if getattr(n,"name",None) in ("need","elapsed","safe_age","is_valid"))
    assert len(parts)==6
    src="\n\n".join(ast.get_source_segment(text,n) for n in parts)
    a=text.index("        batch_open=f.open()")
    b=text.index("        if not self.halt",a)
    d=text.index("        if not cycle['screen_us']",b)
    return src,textwrap.dedent(text[a:b]),textwrap.dedent(text[b:d])


def price(source, wall_delta, tick_delta, *, residue=999, earlier_by=0):
    prior=(10002*N+residue,2*N)
    last=((prior[0]-earlier_by)//1000,prior[1]-earlier_by)
    current=(prior[0]+GAP+wall_delta,prior[1]+GAP+tick_delta)
    env=dict(Fraction=Fraction,clocks=lambda:(current[0]//1000,current[1]),
             exact_clock=lambda:current,JUP="inert",httpx=Box(RequestError=ValueError,HTTPError=RuntimeError))
    exec(compile(source,"<v2 price>","exec"),env)
    records=[]
    async def sink(_):
        records.append(current)
        return Box(status_code=204,headers={})
    base=(10000*10**6,0)
    f=Box(base=base,origin=base,stop=False,start_us=base[0],until_us=base[0]+900*10**6,
          clock_limit=30*N,usable_ns=900*N,allow=lambda *_:1,open=lambda:True,
          visited=set(),suspended=set(),last=last,last_exact=prior,new_slots={1:1},mid=(1,),
          position=2,requests=[],counters=Counter(),tally=Counter(),send_tries=0,
          states=Counter(),rejects=Counter(),backend=Box(handle_async_request=sink))
    f.window=lambda t:env["window"](f,t)
    try:
        PRE["EIGHT"]["drive"](env["transmit"](f,Box(url=Box(host="inert")),"price"))
    except ValueError:
        assert not records and not f.requests and f.stop
    assert len(records)==int(min(wall_delta,tick_delta)>=0)
    if records:
        assert f.last_exact==current==(f.requests[0]["send_wall_ns"],f.requests[0]["send_ns"])
    return len(records)


def chronology(source):
    env=dict(Fraction=Fraction)
    exec(compile(source,"<v2 interval>","exec"),env)
    valid=env["is_valid"]
    edge=10_004*N
    lower=Box(wall=Fraction(edge,N),tick=4*N,budget=Fraction(20))
    same=Box(wall=Fraction(edge+800,N),tick=4*N,budget=Fraction(20))
    prior=valid(lower,(edge//1000-1,4*N))
    same_bin=valid(same,(edge//1000,4*N))
    earlier_exact=Fraction(edge+700,N)>=same.wall
    later_exact=Fraction(edge+900,N)>=same.wall
    assert (prior,same_bin,earlier_exact,later_exact)==(False,True,False,True)
    assert not valid(lower,(edge//1000,4*N-1))
    assert valid(lower,(edge//1000+20_000_000-1,24*N))
    assert not valid(lower,(edge//1000+20_000_000,24*N))
    return dict(previous_bin=prior,partial_bin=same_bin,exact_before=earlier_exact,
                exact_after=later_exact)


def late_stop(block):
    held=[]
    rows=[dict(position=1,slot=i,fresh_all=True) for i in (1,2)]
    tests={i:Box(wire=Box(hold=lambda i=i:held.append(i))) for i in (1,2)}
    start={i:dict(attempt=dict(event="pair",fresh_now=True)) for i in tests}
    ended=[]
    scope=dict(p=1,f=Box(open=lambda:False),self=Box(halt=False,details=rows,end=lambda *a:ended.append(a)),
               tests=tests,start=start)
    exec(compile(block,"<v2 final stop>","exec"),scope)
    assert held==[1,2] and ended==[(1,"guard_closed")]
    assert not any(r["fresh_all"] for r in rows)
    assert not any(r["attempt"]["fresh_now"] for r in start.values())
    return len(held)


def compute():
    if not __debug__:
        raise ValueError("Assertions required")
    old=PRE["verify"]()
    source,close,stop=reader()
    sends=[PRE["simulate"](source,1),PRE["simulate"](source,5),PRE["simulate"](source,5,drift_ms=0)]
    assert sends==old["proposed_handoffs"]
    post=[PRE["publication"](close,delay) for delay in (10_000_000,250_000_000)]
    assert post==[[True,True],[False,True]] and PRE["publication"](close,0,allowed=False)==[False,False]
    spacing={}
    for delta in (0,10_000_000):
        spacing[str(delta)]=[price(source,w,t,earlier_by=delta)
                             for w,t in ((-999,0),(-1,0),(0,-1),(0,0),(1,1))]
    pins={n:sha256((HERE/n).read_bytes()).hexdigest() for n in (
        "handoff.py","Reader60.txt","Publish60.txt","v2check.py","Result.json")}
    return dict(v2_sha256=DIGEST,sha256=pins,previous=old,handoffs=sends,publication=post,
                late_stop_holds=late_stop(stop),outer_price_spacing=spacing,
                lower_bound=chronology(source))


def verify():
    outcome=compute()
    if outcome!=json.loads((HERE/"Handoff.json").read_bytes()):
        raise ValueError("Reader checks changed")
    return outcome


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
