"""Deterministic dual-clock boundary tests. All market and clock inputs are artificial."""
from __future__ import annotations
import ast
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace as Box

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
RELEASE="4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897"
GUARD="43db6617f443854de6108d1de50b77d0ec4b9f87bca404696773c154895f9435"
FIRST="44a25f716a6d65e10e4f95b65b7a200d1a6a85c0177002ebc430b1445351cdf5"
CURRENT="55d61625b77771b67eb309311207d3ec64a98672645d647ef07590885e01b69e"
NS=10**9
GAP=2_125_000_000
UTC=1_800_000_000
STEPS=("entry","entry_done","sale","sale_done","finish","review","publish")
DEFAULT=(5.,5.125,7.25,7.5,7.625,8.,8.25)


def need(test,label):
    if not test:
        raise AssertionError(label)


def pinned(path,digest):
    raw=path.read_bytes()
    need(sha256(raw).hexdigest()==digest,"changed "+path.name)
    return raw


def at(offset,w=0,m=0):
    ns=round(offset*NS)
    return UTC*NS+ns+w,100*NS+ns+m


def wire(t):
    return t[0]//1000,t[1]


def shift(t,w=0,m=0):
    return t[0]+w,t[1]+m


def original():
    tree=ast.parse(pinned(ROOT/"operator/study/release.py",RELEASE))
    funcs=[n for n in tree.body if getattr(n,"name","") in ("need","us","clocks","elapsed")]
    comparison,=[n for n in ast.walk(tree) if isinstance(n,ast.Compare) and n.lineno==335]
    gate=compile(ast.Expression(comparison),"release spacing","eval")
    fake=Box(time_ns=lambda:reading[0],monotonic_ns=lambda:reading[1])
    e=dict(time=fake)
    exec(compile(ast.Module(funcs,[]),"release clocks","exec"),e)
    def project(t):
        nonlocal reading
        reading=t
        return e["clocks"]()
    reading=at(0)
    def allowed(a,b):
        return eval(gate,dict(self=Box(last=project(a)),t=project(b)))
    totals=[]
    for early in (0,1,999,1000):
        accepted=0
        for residue in range(1000):
            prior=at(1,w=residue)
            current=shift(prior,GAP-early,GAP)
            accepted+=allowed(prior,current)
            need(not allowed(prior,shift(prior,GAP,GAP-1)),"monotonic gap rounded")
        need(accepted==1000-early,"UTC floor residue count")
        totals.append(accepted)
    prev=at(1,w=999)
    need(allowed(prev,shift(prev,GAP-999,GAP)),"old short spacing")
    need(e["elapsed"](project(prev),project(shift(prev,-1,1)))==1,"masked UTC reversal")
    start=at(2.)
    end=shift(start,12*NS+999,12*NS)
    need(e["elapsed"](project(start),project(end))==12*NS,"upper-bound loss")
    # A slow callback between clock sample and actual handoff cannot be charged to the wire spacing.
    first=at(2.)
    second=at(4.125)
    actual=shift(first,125000000,125000000)
    need(allowed(first,second) and not allowed(actual,second),"hidden first-leg latency")
    return dict(residues=1000,short_by_ns=[0,1,999,1000],accepted=totals,
                missed_rollback_ns=1,missed_pair_overrun_ns=999,hidden_delay_gap_ns=second[0]-actual[0])


class Row:
    """Simulate wall readings floored at handoff and exact samples after synchronous work."""
    def __init__(self,bind,gate,*,changes=None,base=None,anchor=None,stage=None,cycle=1,
                 mint_age=0,price_age=0):
        self.c=Box(mint="asset",pair="pool",creator="creator",quote_mint="stable",
                   migration_source="Solana finalized · PumpSwap",audit_at=UTC-5.,macro_at=UTC-5.,
                   flow_at=UTC-1.,sale_at=UTC-2.,observed_at=UTC-1.,migration_at=UTC+2.)
        for k,v in (changes or {}).items():
            setattr(self.c,k,v)
        def header(age):
            return Box(wall=UTC+1.,tick_ns=at(1.)[1],age=age,date_age=0.)
        self.proof=Box(cycle=cycle,mint_clock=header(mint_age),price_clock=header(price_age))
        self.samples=0
        self.now=at(4.)
        self.price=wire(at(1.))
        self.entry=None
        self.checks=Box(market=lambda *_:True,warning=lambda _:False,eligible=lambda *_:True,
                   priced=lambda *_:True,reference_usdc=lambda *a,**kw:1.,
                   clear=lambda _:True,clock=self.clock)
        self.obj=bind(gate,self.c,self.proof,cycle=cycle,base=wire(at(0)) if base is None else base,
                      anchor=wire(at(2.25)) if anchor is None else anchor,
                      stage=wire(at(4.)) if stage is None else stage,rate=1.,checks=self.checks)
        need(self.samples==0,"unexpected sample at bind")

    def clock(self):
        self.samples+=1
        return self.now

    def step(self,name,stamp,**opts):
        self.now=opts.get("after",stamp)
        prior=opts.get("previous",self.price if name=="entry" else self.entry if name=="sale" else None)
        result=self.obj.step(name,self.c,self.proof,opts.get("input",wire(stamp)),previous=prior)
        if result is not None:
            need(type(result) is tuple and result==wire(self.now),"wrong effective "+name)
            need(self.obj.stamp==self.now,"lost exact "+name)
            if name=="entry":
                self.entry=result
        return result is not None

    def prefix(self,name):
        for step,t in zip(STEPS,DEFAULT,strict=True):
            if step==name:
                break
            need(self.step(step,at(t)),"prefix "+step)
            if step=="review":
                need(self.obj.through(step,at(t)),"review seal")
        return self


def challenge(bind,gate):
    failed=[]
    counts={}
    def trial(group,name,expected,fn):
        counts[group]=counts.get(group,0)+1
        try:
            actual=fn()
        except Exception as exc:
            actual=type(exc).__name__
        if actual is not expected:
            failed.append(f"{group} {name} got {actual}, wanted {expected}")
    def row(**kw):
        return Row(bind,gate,**kw)
    def probe(name,t,**kwargs):
        r=row().prefix(name)
        ok=r.step(name,t,**kwargs)
        if not ok:
            need(not r.obj.complete and not r.step(name,at(9)),"failed step revived")
        return ok
    def external(w,m):
        r=row(stage=wire(at(3.)))
        return r.step("entry",at(3.125,w=w,m=m))
    # Unknown external prior can be anywhere through prior_us*1000 + 999 ns.
    for w in (-1,0,998,999,1000):
        for m in (-1,0,1):
            trial("external",f"{w}/{m}",w>=999 and m>=0,lambda:external(w,m))
    def own(residue,w,m):
        r=row()
        need(r.step("entry",at(5,w=residue)) and r.step("entry_done",at(5.125)),"own entry")
        return r.step("sale",at(7.125,w=residue+w,m=m))
    for tail in (0,1,499,999):
        for w,m in ((-1,0),(0,-1),(0,0),(0,1),(1,0)):
            trial("own",f"{tail}/{w}/{m}",min(w,m)>=0,lambda:own(tail,w,m))
    for t in (None,wire(at(1)),wire(at(5.001)),wire(at(5.,m=1)),wire(at(2.125))):
        trial("interleaved",str(t),False,lambda:probe("sale",at(8.),previous=t))
    trial("interleaved","missing previous price",False,lambda:probe("entry",at(5),previous=None))
    trial("interleaved","previous later than call",False,
          lambda:probe("entry",at(5),previous=wire(at(6)),after=at(8.5)))
    def lag(t,start=7.125):
        r=row()
        need(r.step("entry",at(5.),after=at(5.125)),"hidden work before first wire")
        need(r.step("entry_done",at(6.)),"entry reply")
        return r.step("sale",at(start),after=t)
    trial("callback","sale too early",False,lambda:lag(at(7.125)))
    trial("callback","sale early before callback",False,lambda:lag(at(7.25)))
    trial("callback","sale at actual deadline",True,lambda:lag(at(7.25),7.25))
    for step,raw in zip(STEPS,DEFAULT,strict=True):
        nominal=at(raw)
        for w,m in ((-1,0),(0,-1)):
            trial("callback",step+str((w,m)),False,
                  lambda:probe(step,nominal,after=shift(nominal,w,m)))
    # Aligned synthetic evidence headers. Two unknown floor tails for header to anchor to
    # stage, and a third for the base used in wall-only evidence. Keep the nominal sample
    # aligned to a microsecond and perturb only the exact post-callback sample.
    for field,threshold in (("audit_at",600),("sale_at",120),("macro_at",600),("flow_at",120)):
        for step,when in (("entry",5.),("sale",7.25),("review",8.),("publish",8.25)):
            for w,m in ((-2998,-2998),(-2997,-2997),(-2996,-2997),(-2997,-2996),(0,0),(1,0),(0,1)):
                trial("ages",field+step+str((w,m)),max(w,m)<=-2997,
                      lambda:row(changes={field:UTC+when-threshold}).prefix(step).step(
                          step,at(when-.01),after=at(when,w,m)))
    for kwargs in (dict(mint_age=23),dict(price_age=53)):
        for w,m in ((-1999,-1999),(-1998,-1998),(-1998,-1997),(-1997,-1998),(0,0)):
            trial("headers",str(kwargs)+str((w,m)),max(w,m)<=-1998,
                  lambda:row(**kwargs).prefix("review").step("review",at(7.99),after=at(8,w,m)))
    for bad in (None,[],(True,1),(1,False),(-1,0),(0,0),(1.,2),(1,),wire(at(5.))+(1,)):
        trial("malformed","initial "+str(bad),False,lambda:probe("entry",at(5.),input=bad))
        trial("malformed","effective "+str(bad),False,lambda:probe("sale",at(7.25),after=bad))
        trial("malformed","prior "+str(bad),False,lambda:probe("entry",at(5.),previous=bad))
    for field in ("base","anchor","stage"):
        for bad in ([],(1.,1),(True,False),at(2.),(0,0),wire(at(6.))):
            trial("malformed",field+str(bad),False,lambda:row(**{field:bad}).step("entry",at(5.)))
    for cy in (True,1.,0,-1,1,12,13):
        trial("malformed","cycle "+str(cy),type(cy) is int and 1<=cy<=12,
              lambda:row(cycle=cy).step("entry",at(5.)))
    trial("interleaved","previous before base",False,lambda:probe("entry",at(5.),previous=wire(at(-1))))
    trial("interleaved","prior tick future",False,
          lambda:probe("entry",at(5.),previous=wire(at(1.,m=5*NS)),after=at(9.)))
    trial("interleaved","prior UTC future",False,
          lambda:probe("entry",at(5.),previous=wire(at(1.,w=5*NS)),after=at(9.)))
    def split(w,m):
        r=row().prefix("sale_done")
        need(r.step("sale_done",at(7.5),after=at(7.625)),"sale reply")
        return r.step("finish",at(7.625,w,m),after=at(8.))
    for w,m in ((-1,0),(0,-1),(0,0)):
        trial("interleaved","receipt to finish"+str((w,m)),not(w or m),lambda:split(w,m))
    def receipt(clear):
        r=row().prefix("sale_done")
        r.checks.clear=clear
        return r.step("sale_done",at(7.5))
    for label,bad in (("missing",lambda _:None),("integer",lambda _:1),
                      ("false",lambda _:False),("exception",lambda _:1/0)):
        trial("callback","non-clear receipt "+label,False,lambda:receipt(bad))
    def budget(step,entry,when,tail):
        r=row()
        for name,dt in zip(STEPS,(0,.25,2.25,2.5,3.,3.25,3.5),strict=True):
            if name==step:
                return r.step(step,at(when-.125),after=shift(at(when),*tail))
            need(r.step(name,at(entry+dt)),"budget prefix "+name)
    for tail in ((-1,-1),(-1,0),(0,-1),(0,0),(1,0),(0,1)):
        for step in ("sale_done","finish"):
            trial("pair",step+str(tail),max(tail)<=0,lambda:budget(step,5,17,tail))
            trial("stage",step+str(tail),max(tail)<0,lambda:budget(step,13,24,tail))
    trial("stage","review after pricing",True,lambda:budget("review",13,25,(0,0)))
    def seal(step,t,duplicate=False):
        r=row().prefix(step)
        need(r.step(step,at(8. if step=="review" else 8.25)),"seal precursor")
        need(r.obj.complete is False,"early completion")
        ok=r.obj.through(step,t)
        if duplicate:
            need(ok,"first seal")
            ok=r.obj.through(step,t)
        need(r.obj.complete is (ok and step=="publish"),"completion flag")
        return ok
    for step in ("review","publish"):
        for w,m in ((-1999,-1999),(-1998,-1999),(-1999,-1998),(-1,-1),(0,-1),(-1,0),(0,0)):
            trial("seals",step+str((w,m)),max(w,m)<-1998,lambda:seal(step,at(30.,w,m)))
        trial("seals",step+" duplicate",False,lambda:seal(step,at(9.),True))
        trial("seals",step+" units",False,lambda:seal(step,wire(at(9.))))
    def missing_review():
        r=row().prefix("review")
        need(r.step("review",at(8.)),"unsealed review")
        return r.step("publish",at(8.25))
    trial("seals","publication before common review",False,missing_review)
    def stop():
        r=row().prefix("sale")
        r.obj.hold()
        return r.step("sale",at(7.25))
    trial("seals","terminal hold",False,stop)
    return dict(groups=counts,cases=sum(counts.values()),failures=failed)


def limits(bind,gate):
    """Distinguish what a single-slot call can observe from facts only its caller knows."""
    def row(**kw):
        return Row(bind,gate,**kw)
    earlier,latest=wire(at(1)),wire(at(2.25))
    supplied=[row().step("entry",at(4.125),previous=prev) for prev in (earlier,latest)]
    need(supplied==[True,False],"authoritative prior control")
    def invisible(t):
        r=row()
        need(r.step("entry",at(5,w=999)),"exact entry lost")
        return r.step("entry_done",t,after=at(5,w=999,m=1))
    equal=at(5,w=999,m=1)
    back=at(5,w=998,m=1)
    need(wire(equal)==wire(back) and invisible(equal) and invisible(back),"bin ambiguity")
    r=row()
    need(r.step("entry",at(5)) and r.step("entry_done",at(5.25))
         and r.step("sale",at(7.125)),"control at recorded spacing")
    hypothetical=at(7.125)[0]-at(5.125)[0]
    need(hypothetical<GAP,"hidden work after last sample")
    def drift(ns):
        r=row().prefix("sale_done")
        need(r.step("sale_done",at(7.5),after=at(7.5,w=ns)),"split receipt")
        return r.step("finish",at(17))
    drifted=[drift(n) for n in (0,1)]
    need(drifted==[True,False],"split-clock conservative hold")
    def close(t):
        first=row(changes=dict(audit_at=UTC+9-600)).prefix("publish")
        second=row().prefix("publish")
        need(first.step("publish",at(8.25)) and second.step("publish",at(9.125)),"batch setup")
        return [first.obj.through("publish",t),second.obj.through("publish",at(9.125))]
    local=close(at(8.25))
    shared=close(at(9.125))
    need(local==[True,True] and shared==[False,True],"common close control")
    return dict(first_entry_with_old_then_latest=supplied,indistinguishable_recovered_utc_ns=1,
                hypothetical_post_sample_gap_ns=hypothetical,pair_at_12s_then_1ns_split=drifted,
                individual_closes=local,common_close=shared)


def verify():
    def binder(path,digest):
        env={}
        exec(compile(pinned(path,digest),str(path),"exec"),env)
        return env["bind"]
    gate=binder(HERE.parents[1]/"eight/guard.py",GUARD)
    old=binder(HERE.parent/"FirstAdapter.txt",FIRST)
    current=binder(HERE.parent/"adapter.py",CURRENT)
    first=challenge(old,gate)
    need(len(first["failures"])==8 and all("got True, wanted False" in msg
        for msg in first["failures"]),"lost historical evidence")
    latest=challenge(current,gate)
    need(latest["cases"]==288 and not latest["failures"],latest)
    return dict(release=original(),first=first,current=latest,
                limits=limits(current,gate),current_sha256=CURRENT)


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True,allow_nan=False))
