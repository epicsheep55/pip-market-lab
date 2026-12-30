"""Offline comparison of the updated enrollment path against its frozen field reader."""
from contextlib import nullcontext
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
from types import SimpleNamespace as NS
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
LOCAL = {"__file__":str(HERE / "verify.py"), "__name__":"baseline_test_helpers"}
exec(compile((HERE/"verify.py").read_bytes(),"<local test helpers>","exec"),LOCAL)
FRAME, TOKEN = LOCAL["frame"], LOCAL["token"]
LO, HI = LOCAL["LO"], LOCAL["HI"]


class Refusal(Exception):
    pass


def simulate(branch, frames, *, edge="", vote_timeout="", interrupted="", stop="", corrupt=""):
    events = []
    f = NS(position=0,until_us=HI,stop=False,phase="idle",base=(LO,LO*1000))
    def clocks():
        stamp = LO + f.position*40_000_000
        if f.phase == "review":
            actual = {"early":stamp-1,"last":HI-1,"cutoff":HI,"late":HI+1}.get(edge,stamp)
            return actual,stamp*1000
        return stamp,stamp*1000
    def begin(p):
        assert p == f.position+1
        f.position, f.phase = p, "discovery"
        f.base = clocks()
    f.begin = begin
    f.open = lambda:not f.stop and f.base[0] <= clocks()[0] < HI
    async def discover(client,p,seen):
        assert client is None
        return frames.get(p,FRAME())
    async def screen(client,rows,*,cycle_started,position,warnings):
        out = [NS(index=i,position=position,cycle_started=cycle_started,candidate=t,proof=True,
                  reason=t.status,flags=dict(macro=t.macro,tape_checked=False)) for i,t in enumerate(rows)]
        if corrupt == "screen":
            out[0].index = False
        return out
    async def observe(client,rows,**kw):
        return rows
    def retain(row,observed,**kw):
        assert row.candidate is observed
        flags = dict(row.flags,tape_checked=observed.ok != "untaped")
        kept = NS(**(vars(row) | dict(flags=flags)))
        if corrupt == "retained":
            kept.index, kept.position = bool(row.index), bool(row.position)
        return kept
    ref = {}
    def plan(t,book):
        return NS(amount=t.size if book is ref else .8)
    class Voters:
        async def evaluate(self,t,book,now):
            if t.mint == vote_timeout:
                raise TimeoutError
            votes = [dict(agent=str(i),vote="NO") for i in range(12)]
            return NS(votes=votes,yes=0,faults=[],approved=False),plan(t,book)
    e = dict(Decimal=Decimal,Pair=LOCAL["isolated"]("dataset/field/collector.py","Pair")["Pair"],
             re=re,clocks=clocks,us=lambda:clocks()[0],wall=lambda:(clocks()[0]/1e6,clocks()[1]),
             REFERENCE=ref,EIGHT={},make_plan=plan,market=lambda t,_:not t.risk,patch=patch,
             VotingEngine=Voters,time=NS(time=lambda:clocks()[0]/1e6),checks=NS(Unavailable=Refusal),
             asyncio=NS(timeout=lambda _:nullcontext()),discover=NS(discover=discover,_Run=NS(_quotes=None)),
             safety=NS(screen=screen,retain_tape=retain),observe=NS(observe=observe),
             diagnosis=lambda t:[],trigger=lambda t:"none",ENTRY_READY="ready")
    exec(compile(branch,"<isolated comparison>","exec"),e)
    class Inert(e["Attempt"]):
        def prepare(self):
            events.append(("prepare",self.position,self.slot))
            if self.c.ok == "error":
                raise ValueError
            if self.c.ok == "refusal":
                raise Refusal
            return self.c.ok
        def guard(self):
            return f.open()
        async def run(self):
            events.append(("run",self.position,self.slot))
            self.applied = True
            self.end = clocks()
            if self.c.mint == interrupted:
                raise TimeoutError
            self.failed = dict(method=self.method.lower(),bps=self.bps,amount=self.raw,
                               event="entry_refused",reason="entry_impact")
            if self.c.mint == stop:
                f.stop = True
        def review(self,at):
            return self.c
        def close(self):
            return self.failed
    e["Attempt"] = Inert
    study = e["Study"](f,None)
    task = e["projection"](study,f)
    try:
        task.send(None)
    except StopIteration as done:
        cycles = done.value
    else:
        raise AssertionError("Unexpected asynchronous dependency")
    reader = LOCAL["reader"]()
    envelope = dict(start_us=LO,until_us=HI,cycles=cycles)
    out = NS(study=study,cycles=cycles,events=events,explain=e["explain"],error=None)
    try:
        out.schedule = reader["schedule"](envelope)
        out.report = reader["report"](envelope)
    except ValueError as error:
        out.error = str(error)
    return out


def verify():
    if not __debug__:
        raise ValueError("Assertions required")
    source = (LOCAL["ROOT"]/"operator/study/compare.py").read_bytes()
    branch = LOCAL["extract"](source)
    def run(frames,**opts):
        return simulate(branch,frames,**opts)
    control = run({i:FRAME(TOKEN(str(i))) for i in range(1,13)})
    assert control.report["assigned"] == 12 and not control.report["breaches"]
    for p,(arm,cycle) in enumerate(zip(LOCAL["ARMS"],control.cycles,strict=True),1):
        row, = cycle["rows"]
        a = row["attempt"]
        assert (row["coin"],row["pool"],row["started"]) == (p,p,False)
        assert (a["method"],a["bps"]) == (("order",74) if arm == "A" else ("build",75))
    mix = run({1:FRAME(TOKEN("a",status="sale_missing"),TOKEN("b",prepare=False),TOKEN("c")),
               2:FRAME(TOKEN("a",pool="changed",size=.82),TOKEN("d",size=.75),TOKEN("c")),
               4:FRAME(TOKEN("e"),TOKEN("f"),TOKEN("g"))})
    assert mix.cycles[2]["rows"] == [] and mix.report["assigned"] == 5
    assert [(r["slot"],r["coin"],r["pool"],r["amount"]) for r in mix.cycles[1]["rows"]] == [
        (1,1,4,820000),(2,4,5,750000),(3,3,3,500000)]
    assert [op for op,p,_ in mix.events if p == 4] == ["prepare"]*3 + ["run"]*3
    assert [r["state"] for r in mix.schedule[1]["rows"]] == ["repeat","assigned","repeat"]
    for slots,omitted in (("1,3",2),("1,2",3),("2,3",1)):
        gap = run({1:FRAME(TOKEN("a"),TOKEN("b"),slots=slots,ranked=3),2:FRAME(TOKEN("later"))})
        assert gap.report["unresolved_positions"] == list(range(1,13)) and not gap.events
        assert gap.study.info[0]["unresolved_slots"] == [omitted]
        assert [r["slot"] for r in gap.study.info[0]["unassigned_observations"]] == list(map(int,slots.split(",")))
    labels = run({1:FRAME(TOKEN("x",prepare="error"),TOKEN("y",prepare=False),TOKEN("z",prepare="refusal")),
                  2:FRAME(TOKEN("x",pool="other"),TOKEN("w",prepare="untaped"))})
    assert labels.report["assigned"] == 0
    states = [r["state"] for pos in labels.schedule for r in pos["rows"]]
    assert states == ["preflight_unknown","preflight_blocked","preflight_blocked","repeat","preflight_unknown"]
    for side in ("entry","exit"):
        for text,code in (("invalid platform fee","fee_invalid"),("missing price impact","impact_unknown"),
                          ("invalid price impact","impact_unknown"),("inconsistent price impact","impact_unknown"),
                          ("expired market evidence","market_expired"),("Impact 1.01%","impact")):
            assert control.explain(side+" "+text,[]) == side+"_"+code
        assert control.explain(side+" expired round trip",[]) == "pair_elapsed"
    pair = {1:FRAME(TOKEN("a"),TOKEN("b"))}
    for opts,n in (({"vote_timeout":"b"},2),({"interrupted":"b"},1),({"stop":"a"},1)):
        case = run(pair,**opts)
        assert not case.error and case.report["assigned"] == 2
        counts = case.report["rounds"][0]["groups"][0]["counts"]
        assert counts["failure"] == n and counts["missing"] == 2-n
    edges = {}
    for edge in ("last","cutoff","late","early"):
        x = run(pair,edge=edge)
        saved = x.study.info[0].get("interrupted_known_rows",[])
        edges[edge] = dict(reader_error=x.error,assigned=None if x.error else x.report["assigned"],
                           stored_refusals=sum(bool(r["attempt"]) for r in saved))
    assert edges["last"]["assigned"] == 2
    first = {1:FRAME(TOKEN("a"))}
    assert run(first,corrupt="screen").report["assigned"] == 0
    retained = run(first,corrupt="retained").report["assigned"]
    return dict(sha256=sha256(source).hexdigest(),full_schedule=12,mixed_assignments=5,
                recovered_refusals=2,gaps_stopped=3,preflight_states=states,
                refusal_labels=14,review_edges=edges,boolean_retained_ordinal_assigned=retained)


if __name__ == "__main__":
    print(json.dumps(verify(),sort_keys=True))
