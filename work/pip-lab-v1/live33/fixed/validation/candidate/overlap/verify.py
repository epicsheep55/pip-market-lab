"""Isolated synthetic enrollment and refusal labels. No application imports or requests."""
import ast
from collections import Counter
from contextlib import nullcontext
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
from types import SimpleNamespace as NS
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SNAPSHOT = "6e477b9f00105093f965c763fdf42809d8771a7fe9ed6444e40111c3b5c7264c"
ARMS = "ABBABAABABBA"
LO = 100_000_000
HI = LO + 900_000_000


def isolated(path, names, **scope):
    wanted = set(names.split())
    tree = ast.parse((ROOT / path).read_bytes())
    tree.body = [n for n in tree.body if (
        isinstance(n, (ast.FunctionDef,ast.ClassDef)) and n.name in wanted or
        isinstance(n,ast.Assign) and ast.unparse(n.targets[0]) in wanted)]
    assert len(tree.body) == len(wanted)
    exec(compile(tree,"<isolated reader>","exec"),scope)
    return scope


def reader():
    schedule = isolated("evidence50/protocol/controls/schedule.py",
                        "BLOCKS CONDITIONS KEYS _positive schedule")["schedule"]
    adapter = isolated("evidence50/field/controls/adapter.py", "WINDOW_US ENVELOPE CYCLE ROW _shape schedule",
                       _schedule=schedule)
    baseline = isolated("evidence50/protocol/accounting.py","HEAD BODY FAIL GROUP classify")
    return isolated("evidence50/field/second.py","HEAD CLOCK PAIR EVENTS decide report",
                    Counter=Counter,re=re,baseline=baseline,schedule=adapter["schedule"])


def token(name, *, pool=None, size=.5, status="ready", prepare=True, macro=True, risk=False):
    return NS(mint=name,pair=pool or name+"_pool",size=size,status=status,ok=prepare,
              macro=macro,macro_at=990.,risk=risk)


def frame(*candidates,slots=None,ranked=None,unknown=False):
    count = len(candidates)
    slots = slots if slots is not None else ",".join(str(i+1) for i in range(count))
    ranked = ranked if ranked is not None else count
    state = "unknown" if unknown else "partial" if count != ranked else "selected" if count else "empty"
    return list(candidates),dict(slots=slots,ranked=ranked,state=state,selected=count)


def extract(source):
    """Exclude global initializers, every request method, all I/O and the real study entry point."""
    nodes = []
    for n in ast.parse(source).body:
        if isinstance(n,ast.Assign) and ast.unparse(n.targets[0]) == "METHODS":
            nodes.append(n)
        if isinstance(n,ast.FunctionDef) and n.name in {"need","amount","explain","missing","page","elapsed"}:
            nodes.append(n)
        if isinstance(n,ast.ClassDef) and n.name in {"Study","Attempt"}:
            if n.name == "Attempt":
                n.body = [a for a in n.body if getattr(a,"name",None) == "__init__"]
            nodes.append(n)
        if isinstance(n,ast.AsyncFunctionDef) and n.name == "acquire":
            loop, = [x for x in ast.walk(n) if isinstance(x,ast.For) and ast.unparse(x.target) == "p"]
            end, = [i for i,a in enumerate(loop.body) if ast.unparse(a) == "s.ledger.append(rec)"]
            loop.body = loop.body[:end+1]
            proj = ast.parse("async def projection(s, f):\n    pass").body[0]
            proj.body = ast.parse("offline=True\nhi=f.until_us").body+[loop,ast.Return(
                value=ast.parse("s.ledger",mode="eval").body)]
            nodes.append(proj)
    raw = (ast.unparse(ast.fix_missing_locations(ast.Module(nodes,[])))+"\n").encode()
    assert b"start(" not in raw and b"store(" not in raw and b"await s.collect(p)" in raw
    return raw


def simulate(frames, *, fail_vote=None, stop_after=None, branch=None, fail_run=None, review_jump=False):
    raw = branch or (HERE/"Original.txt").read_bytes()
    if branch is None:
        assert sha256(raw).hexdigest() == SNAPSHOT
    pair = isolated("dataset/field/collector.py","Pair")["Pair"]
    log = []
    class Fence:
        position = 0
        until_us = HI
        stop = False
        def begin(self,p):
            assert p == self.position+1
            self.position = p
            self.base = clocks()
            self.phase = "discovery"
        def open(self):
            return not self.stop and clocks()[0] < HI

    f = Fence()
    def clocks():
        stamp = LO + f.position*40_000_000
        if review_jump and getattr(f,"phase",None) == "review":
            return HI,stamp*1000
        return stamp,stamp*1000
    async def discover(client,p,seen):
        assert client is None
        return frames.get(p,frame())
    async def screen(client,rows,**kw):
        return [NS(index=i,candidate=t,proof=True,reason=t.status,
                   flags=dict(macro=t.macro,tape_checked=False)) for i,t in enumerate(rows)]
    async def observe(client,rows,**kw):
        return rows
    def retain(row,observed,**kw):
        assert row.candidate is observed
        row.flags["tape_checked"] = True
        return row
    def plan(t,book):
        return NS(amount=t.size if book is ref else .8)
    class Voters:
        async def evaluate(self,t,book,now):
            if t.mint == fail_vote:
                raise TimeoutError
            votes = [dict(agent=str(i),vote="NO") for i in range(12)]
            return NS(votes=votes,yes=0,faults=[],approved=False),plan(t,book)
    ref = {}
    scope = dict(Decimal=Decimal,Pair=pair,re=re,clocks=clocks,us=lambda:clocks()[0],
                 REFERENCE=ref,EIGHT={},make_plan=plan,market=lambda t,_:not t.risk,
                 VotingEngine=Voters,time=NS(time=lambda:clocks()[0]/10**6),
                 asyncio=NS(timeout=lambda _:nullcontext()),patch=patch,
                 discover=NS(discover=discover,_Run=NS(_quotes=None)),
                 safety=NS(screen=screen,retain_tape=retain),observe=NS(observe=observe),
                 diagnosis=lambda t:[],trigger=lambda t:"unavailable",ENTRY_READY="ready")
    exec(compile(raw,"<frozen isolated enrollment>","exec"),scope)
    class InertAttempt(scope["Attempt"]):
        def prepare(self):
            log.append(("prepare",self.position,self.slot,self.c.mint))
            if self.c.ok == "error":
                raise ValueError("synthetic preflight interruption")
            return self.c.ok
        async def run(self):
            log.append(("refusal",self.position,self.slot,self.c.mint))
            self.applied = True
            self.end = clocks()
            if self.c.mint == fail_run:
                raise TimeoutError
            self.failed = dict(method=self.method.lower(),bps=self.bps,amount=self.raw,
                               event="entry_refused",reason="entry_impact")
            if (self.position,self.slot) == stop_after:
                f.stop = True
        def review(self,t):
            return self.c
        def close(self):
            return self.failed
    scope["Attempt"] = InertAttempt
    study = scope["Study"](f,None)
    job = scope["projection"](study,f)
    try:
        job.send(None)
    except StopIteration as done:
        cycles = done.value
    else:
        raise AssertionError("Unexpected external dependency")
    envelope = dict(start_us=LO,until_us=HI,cycles=cycles)
    r = reader()
    return NS(study=study,cycles=cycles,log=log,schedule=r["schedule"](envelope),
              report=r["report"](envelope),explain=scope["explain"])


def verify():
    if not __debug__:
        raise ValueError("Assertions required")
    original = (ROOT / "operator/study/prototype.py").read_bytes()
    if sha256(original).hexdigest().startswith("b987b943b4c2"):
        assert sha256(extract(original)).hexdigest() == SNAPSHOT
    all_positions = simulate({p:frame(token(str(p))) for p in range(1,13)})
    assert all_positions.report["assigned"] == 12 and not all_positions.report["breaches"]
    for p,(arm,cycle) in enumerate(zip(ARMS,all_positions.cycles,strict=True),1):
        row, = cycle["rows"]
        a = row["attempt"]
        assert (cycle["position"],row["coin"],row["pool"]) == (p,p,p)
        assert (a["method"],a["bps"]) == (("order",74) if arm == "A" else ("build",75))
        assert row["started"] is False

    mixed = simulate({
        1:frame(token("a",status="sale_missing"),token("b",prepare=False),token("c")),
        2:frame(token("a",pool="other",size=.82),token("d",size=.75),token("c")),
        4:frame(token("e",macro=False),token("f",risk=True),token("g")),
        5:frame(token("b",pool="new"),token("h")),
        6:frame(token("i"),token("j"),token("k"))})
    assert mixed.cycles[2]["rows"] == [] and mixed.schedule[2]["arm"] == "B"
    assert mixed.schedule[3]["arm"] == "A" and mixed.schedule[4]["arm"] == "B"
    assert [r["reason"] for r in mixed.study.diagnostics[:11]] == [
        "sale_missing","common_preflight","assigned","repeat","assigned","repeat",
        "macro_missing","risk_or_stale","assigned","repeat","assigned"]
    p2 = mixed.cycles[1]["rows"]
    assert [(x["slot"],x["coin"],x["pool"],x["amount"]) for x in p2] == [
        (1,1,4,820000),(2,4,5,750000),(3,3,3,500000)]
    assert [x["state"] for x in mixed.schedule[1]["rows"]] == ["repeat","assigned","repeat"]
    assert p2[1]["attempt"]["amount"] == 750000 and p2[0]["attempt"] is p2[2]["attempt"] is None
    assert [op for op,p,slot,m in mixed.log if p == 6] == ["prepare"]*3 + ["refusal"]*3
    assert mixed.report["assigned"] == 7

    gap = simulate({1:frame(token("a"),token("c"),slots="1,3",ranked=3),2:frame(token("d"))})
    assert gap.study.halt["reason"] == "unknown_original_rank" and gap.log == []
    assert [r["slot"] for r in gap.cycles[0]["rows"]] == [1,3]
    assert gap.report["unresolved_positions"] == list(range(1,13))
    tail = simulate({1:frame(token("a"),token("b"),slots="1,2",ranked=3)})
    assert tail.study.halt["reason"] == "unknown_original_rank" and not tail.log
    assert tail.report["unresolved_positions"] == list(range(2,13))
    unknown = simulate({1:frame(unknown=True),2:frame(token("b"))})
    assert unknown.report["unresolved_positions"] == list(range(1,13)) and not unknown.log

    pair = {1:frame(token("a"),token("b"))}
    stopped = simulate(pair,stop_after=(1,1))
    assert stopped.report["assigned"] == 2 and stopped.cycles[0]["rows"][1]["attempt"] is None
    assert stopped.report["rounds"][0]["groups"][0]["counts"]["missing"] == 1
    timeout = simulate(pair,fail_vote="b")
    assert timeout.study.halt["reason"] == "time" and timeout.cycles[0]["rows"] is None
    assert sum(row[0]=="refusal" for row in timeout.log) == 2 and timeout.report["assigned"] == 0
    assert len(timeout.study.details) == 1
    codes = {s:mixed.explain(s,[]) for s in (
        "entry missing price impact","entry invalid price impact","entry inconsistent price impact",
        "exit expired round trip","exit expired market evidence","entry invalid platform fee",
        "entry wrong asset or amount","exit quote timed out","entry no public Jupiter quote (HTTP 400)")}
    assert len({v for k,v in codes.items() if "impact" in k}) == 1
    assert codes["exit expired round trip"] == codes["exit expired market evidence"]
    assert codes["entry wrong asset or amount"] == "entry_asset_or_amount"
    assert codes["exit quote timed out"] == "exit_timeout"
    assert mixed.explain("exit unsupported route split",["exit_candidate_bad_bps"]) == "exit_candidate_bad_bps"
    revision = verify_candidate()
    return dict(arms=ARMS,control_assigned=12,mixed_assigned=mixed.report["assigned"],
                preserved_slots=[1,3],trailing_gap_state=tail.schedule[0]["state"],
                stop_assigned=stopped.report["assigned"],timeout_known_refusals=2,
                timeout_reported_assigned=timeout.report["assigned"],labels=codes,candidate=revision)


def verify_candidate(path=None):
    source = Path(path or ROOT / "operator/study/candidate.py").read_bytes()
    branch = extract(source)
    def run(frames,**opts):
        return simulate(frames,branch=branch,**opts)
    control = run({p:frame(token(str(p))) for p in range(1,13)})
    assert control.report["assigned"] == 12 and not control.report["breaches"]
    assert "".join(p["arm"] for p in control.schedule) == ARMS
    mix = run({1:frame(token("a",status="sale_missing"),token("b",prepare=False),token("c")),
               2:frame(token("a",pool="changed",size=.82),token("d",size=.75),token("c")),
               4:frame(token("e",macro=False),token("f",risk=True),token("g")),
               5:frame(token("b",pool="changed_again"),token("h")),
               6:frame(token("i"),token("j"),token("k"))})
    assert [d["reason"] for d in mix.study.diagnostics[:11]] == [
        "sale_missing","common_preflight","assigned","repeat","assigned","repeat",
        "macro_missing","risk_or_stale","assigned","repeat","assigned"]
    assert mix.cycles[2]["rows"] == [] and mix.report["assigned"] == 7
    assert [(x["slot"],x["coin"],x["pool"],x["amount"]) for x in mix.cycles[1]["rows"]] == [
        (1,1,4,820000),(2,4,5,750000),(3,3,3,500000)]
    assert [op for op,p,slot,m in mix.log if p == 6] == ["prepare"]*3 + ["refusal"]*3
    for slots,omitted in (("1,3",2),("1,2",3),("2,3",1)):
        x = run({1:frame(token("a"),token("b"),slots=slots,ranked=3),2:frame(token("later"))})
        assert x.study.halt["reason"] == "unknown_original_rank" and not x.log
        assert x.report["unresolved_positions"] == list(range(1,13))
        assert x.study.info[0]["unresolved_slots"] == [omitted]
        rows = x.study.info[0]["unassigned_observations"]
        assert [r["slot"] for r in rows] == list(map(int,slots.split(",")))
        assert all(r["preflight"] is r["attempt"] is None for r in rows)
    original = {1:frame(token("a"),token("b"))}
    for kwargs,failures in ((dict(fail_vote="b"),2),(dict(stop_after=(1,1)),1),(dict(fail_run="b"),1)):
        x = run(original,**kwargs)
        assert x.report["assigned"] == 2
        counts = x.report["rounds"][0]["groups"][0]["counts"]
        assert counts["failure"] == failures and counts["missing"] == 2-failures
        assert x.report["unresolved_positions"] == list(range(2,13))
    explain = x.explain
    for side in ("exit","entry"):
        for kind in ("missing","invalid","inconsistent"):
            assert explain(f"{side} {kind} price impact",[]) == side+"_impact_unknown"
        assert explain(side+" expired round trip",[]) == "pair_elapsed"
        assert explain(side+" expired market evidence",[]) == side+"_market_expired"
        assert explain(side+" unexpected transaction or account",[]) == side+"_unexpected_fields"
        assert explain(side+" Impact 1.01%",[]) == side+"_impact"
    try:
        edge = run(original,review_jump=True)
    except ValueError as exc:
        assert str(exc) == "screen or review is out of order or outside the window"
        cutoff = "reader_rejects_projection"
    else:
        cutoff = "assignments_retained" if edge.report["assigned"] == 2 else "assignments_lost"
    interrupted = run({1:frame(token("x",prepare="error"),token("y",prepare=False)),
                       2:frame(token("x",pool="changed"))})
    assert not interrupted.report["assigned"]
    assert interrupted.schedule[1]["rows"][0]["state"] == "repeat"
    states = [row["state"] for row in interrupted.schedule[0]["rows"]]
    return dict(sha256=sha256(source).hexdigest(),control_assigned=12,mixed_assigned=7,
                gaps_unresolved=3,timeout_assigned=2,timeout_refusals_retained=2,
                interrupted_run_missing=1,impact_unknown=6,fee_label=explain("entry invalid platform fee",[]),
                review_clock_at_cutoff=cutoff,preflight_error_and_refusal=states)


if __name__ == "__main__":
    print(json.dumps(verify(),sort_keys=True))
