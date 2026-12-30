"""Offline event accounting checks. All clocks and rows are invented."""
import ast
from collections import Counter
from copy import copy
import json
from pathlib import Path
import runpy
from types import SimpleNamespace as Row


HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[2]
NS = 1_000_000_000
SIDES = ("entry","entry_done","sale","sale_done","finish","review","publish")
EVENTS = dict(zip(SIDES,(3000,3100,5500,5600,5700,6000,6200),strict=True))


def at(ms):
    return 2_000_000_000 + ms*1000, 10*NS + ms*1_000_000


def exact(stamp, extra=0):
    return stamp[0]*1000 + extra, stamp[1] + extra


def original():
    """Only extract bookkeeping functions. No direction, transport or client runs."""
    tree = ast.parse((FIXED/"operator/study/release.py").read_bytes())
    methods = {"Fence":"begin","Study":"rescue","Attempt":"start"}
    nodes = [n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in ("need","elapsed","missing")]
    for cls in tree.body:
        if isinstance(cls,ast.ClassDef) and cls.name in methods:
            nodes.extend(m for m in cls.body if isinstance(m,ast.FunctionDef) and m.name==methods[cls.name])
    pair, = [n for n in ast.parse((FIXED/"dataset/field/collector.py").read_bytes()).body
             if isinstance(n,ast.ClassDef) and n.name=="Pair"]
    assert len(nodes)==6
    env = dict(Counter=Counter,clocks=lambda:at(30_000),us=lambda:at(12_000)[0])
    exec(compile(ast.Module(nodes+[pair],type_ignores=[]),"<isolated bookkeeping>","exec"),env)
    return env


def rescue():
    e = original()
    p = e["Pair"]("order",600000,*at(500))
    a = Row(expect=("entry",),phase=at(500),valid=lambda _:True,issued=0,entry=None,
            method="Order",bps=74,next=600000,pair=p)
    e["start"](a,"entry",at(3000))
    p.receive("entry",600000,998,990,*at(3100))
    a.expect,a.next = ("sale",),990
    e["start"](a,"sale",at(5500))
    p.receive("sale",990,598000,592000,*at(5600))
    result = p.finish(*at(5700),True,True)
    assert p.measures()["sale"]["receipt_ns"]==at(5600)[1]
    # The original Pair accepts a 2.100 s gap. The stricter fence also sees price requests.
    failed = e["Pair"]("order",600000,*at(500),previous=p.last_dispatch)
    failed.start("entry","order",74,600000,*at(7600))
    failed.receive("entry",600000,998,990,*at(7700))
    failed.start("sale","order",74,990,*at(10000))
    refused = failed.fail("sale_refused","exit_malformed")
    assert failed.measures() is None and failed.last_dispatch==at(10000)
    f = Row(position=1,open=lambda:True,base=at(0),last=at(10000),last_leg=at(10000),
            until_us=at(900000)[0])
    def pending(i):
        return dict(slot=i,preflight=True,amount=600000,attempt=result if i==1 else None)
    s = Row(f=f,current=dict(position=1,screen_us=at(0)[0],review_us=None,rows=[]),
            pending={i:pending(i) for i in (1,2,3)},details=[dict(position=1,slot=1,dispatches=2)],
            enrolled={1:Row(issued=2,failed=None),2:Row(issued=2,failed=refused),3:Row(issued=0,failed=None)},
            info=[{}])
    recovered = e["rescue"](s,1)
    first,second,third = recovered["rows"]
    assert first["attempt"]["checks_ok"] is first["attempt"]["fresh_now"] is False
    assert second["attempt"]==refused and third["attempt"] is None
    assert [d["dispatches"] for d in s.details]==[2,2,0]
    assert e["rescue"](s,2)==e["missing"](2)
    recovered["review_us"] = f.until_us
    assert e["rescue"](s,1)==e["missing"](1)
    assert s.info[-1]["interrupted_known_rows"]==[first,second,third]
    e["begin"](f,2)
    assert f.last==f.last_leg==at(10000) and f.active is f.stage is None
    return dict(assigned=sum(r["preflight"] for r in recovered["rows"]),credit=0,
                dispatches=[d["dispatches"] for d in s.details],partial_measures_lost=True,
                preserved_interrupted_rows=len(s.info[-1]["interrupted_known_rows"]))


class Fixture:
    """A single synthetic wire. Sibling cases share clocks, never objects."""
    def __init__(self,adapter,guard,cycle=2,proof_cycle=None):
        self.c = Row(mint="base",pair="pool",quote_mint="stable",creator="issuer",
                     migration_source="Solana finalized · PumpSwap",
                     audit_at=2000.1,observed_at=2000.1,migration_at=2000.35,
                     sale_at=1999.,flow_at=2000.42,macro_at=2000.43)
        def stamp(ms):
            return Row(wall=2000+ms/1000,tick_ns=at(ms)[1],age=0,date_age=0)
        self.proof = Row(cycle=cycle if proof_cycle is None else proof_cycle,
                         mint_clock=stamp(200),price_clock=stamp(300))
        self.tick = exact(at(500),10_000)
        self.previous = at(250)
        self.accept = True
        checks = Row(clock=lambda:self.tick,market=lambda *_: True,warning=lambda *_:False,
                     eligible=lambda *_:True,priced=lambda *_:True,clear=lambda c:self.accept,
                     reference_usdc=lambda *a,**kw:1.)
        self.wire = adapter(guard,self.c,self.proof,cycle=cycle,base=at(0),anchor=at(400),
                            stage=at(500),rate=1.,checks=checks)

    def step(self,name,*,token=None,proof=None,t=None,previous=True):
        t = t or at(EVENTS[name])
        self.tick = exact(t,10_000)
        kw = {"previous":self.previous} if name in ("entry","sale") and previous else {}
        stamp = self.wire.step(name,token or self.c,proof or self.proof,t,**kw)
        if stamp is not None and name in ("entry","sale"):
            self.previous = stamp
        return stamp

    def through(self,name):
        return self.wire.through(name,exact(at(EVENTS[name]),100_000))

    def before(self,name):
        for event in SIDES[:SIDES.index(name)]:
            assert self.step(event) is not None,event
            if event=="review":
                assert self.through(event) is True
            assert self.wire.complete is False
        return self

    def complete(self):
        self.before("publish")
        assert self.step("publish") is not None and self.wire.complete is False
        assert self.through("publish") is True and self.wire.complete is True


def challenge(adapter,guard):
    def new(**kw):
        return Fixture(adapter,guard,**kw)
    new().complete()
    refused = []
    def poisoned(f,wrong,expected,why,**kw):
        assert f.step(wrong,**kw) is None, why
        assert f.step(expected) is None and f.wire.complete is False, "resumed "+why
        refused.append(why)
    other = new(cycle=1)
    for name,after in (("entry_done","sale"),("sale_done","finish")):
        f = new().before(name)
        poisoned(f,after,name,"missing_"+name)
        f = new().before(name)
        poisoned(f,name,name,"cloned_"+name,token=copy(f.c))
        f = new().before(name)
        poisoned(f,name,name,"sibling_"+name,proof=copy(f.proof))
        f = new().before(name)
        poisoned(f,name,name,"previous_cycle_"+name,proof=other.proof)
        f = new().before(name)
        f.accept = False
        assert f.step(name) is None
        f.accept = True
        assert f.step(name) is None and not f.wire.complete
        refused.append("withdrawn_"+name)
        f = new().before(after)
        poisoned(f,name,after,"duplicate_"+name)
    for name in ("entry","sale"):
        f = new().before(name)
        poisoned(f,name,name,"missing_previous_"+name,previous=False)
    f = new().before("sale")
    f.previous = at(250)
    poisoned(f,"sale","sale","price_as_entry")
    f = new()
    f.previous = at(890)  # 2.110 s passes the original Pair, fails the actual fence.
    poisoned(f,"entry","entry","price_gap")
    f = new()
    f.previous = at(-1)
    poisoned(f,"entry","entry","previous_before_cycle")
    f = new()
    f.previous = at(875)
    f.complete()  # Exactly 2.125 s before the positive validation callback.
    # A previous failed sibling still sent at 2200 ms. The wire cannot know
    # about that dispatch when given the earlier price stamp instead.
    truthful,omitted = new(),new()
    truthful.previous = at(2200)
    assert truthful.step("entry") is None and omitted.step("entry") is not None
    omitted.wire.hold()
    f = new(proof_cycle=1)
    poisoned(f,"entry","entry","previous_cycle_binding")
    f = new().before("review")
    assert f.step("review") is not None
    poisoned(f,"publish","publish","missing_review_seal")
    f = new().before("publish")
    assert f.step("publish") is not None and not f.wire.complete
    assert f.wire.through("publish",exact(at(6100))) is False and not f.wire.complete
    assert f.through("publish") is False and not f.wire.complete
    refused.append("publication_rollback")
    # A failed member must not promote itself or cause a sibling to inherit its receipt.
    stopped,clean = new().before("sale_done"),new()
    stopped.wire.hold()
    assert stopped.step("sale_done") is None and not stopped.wire.complete
    clean.complete()
    assert not stopped.wire.complete
    return dict(terminal_refusals=len(refused),missing_receipts_blocked=2,clean_sibling=True,
                requires_latest_send_from_fence=True,
                unsealed_publish_incomplete=True,held_wire_complete=stopped.wire.complete)


def contrast(initial,adapter,guard):
    def trial(bind):
        f = Fixture(bind,guard).before("sale_done")
        f.accept = False
        receipt = f.step("sale_done")
        f.accept = True
        accepted = (receipt is not None, f.step("finish") is not None,
                    f.step("review") is not None, f.through("review"),
                    f.step("publish") is not None, f.through("publish"), f.wire.complete)
        # A callback takes 10 us. That delay must not repair a 5 us premature send.
        early = Fixture(bind,guard)
        wall,mono = at(875)
        early.previous = (wall+5,mono+5000)
        return accepted,early.step("entry") is not None
    before,after = trial(initial),trial(adapter)
    assert before==((True,)*7,True) and after==((False,)*7,False)
    return dict(withdrawn_receipt_completed=[before[0][-1],after[0][-1]],
                premature_send_allowed=[before[1],after[1]])


def verify():
    if not __debug__:
        raise ValueError("Assertions required")
    guard = runpy.run_path(str(HERE.parents[1]/"eight/guard.py"))["bind"]
    adapter = runpy.run_path(str(HERE.parent/"adapter.py"))["bind"]
    initial = runpy.run_path(str(HERE.parent/"FirstAdapter.txt"))["bind"]
    return dict(original=rescue(),wire=challenge(adapter,guard),v1_v2=contrast(initial,adapter,guard))


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
