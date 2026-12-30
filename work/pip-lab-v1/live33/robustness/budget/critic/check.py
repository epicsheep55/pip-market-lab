"""PIP-463 deadline challenge. Real asyncio timeout cancellation, virtual loop clock."""
import asyncio
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "next/data/feeds.py"
PIN = "9151734afe833e115f3b8bc7a59ae41f7af7515650b94a0170b61f899bcf9414"
FX = run_path(str(ROOT / "critic/staged/fixture.py"))
WIRE = FX["wire"]
ORDER = [2,0,1]


def check(ok, msg):
    if not ok:
        raise AssertionError(msg)


class Recovery:
    """Hold the transport in flight, or finish synchronously before timer dispatch."""
    def __init__(self, clock, mode, completed_at):
        self.clock, self.mode, self.completed_at = clock, mode, completed_at
        self.started = False
        self.interrupted = False

    async def wait(self):
        check(self.clock.elapsed == 4, "retry was not started at four seconds")
        self.started = True
        self.clock.elapsed = self.completed_at
        if self.mode in ("outer","cancel"):
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                self.interrupted = True
                raise


async def trial(ns, owner, mode, elapsed, code=200, payload=None):
    clock = ns["time"]
    clock.elapsed = 0
    owner.cooldown.clear()
    owner._rug_retry_blocked = False
    check(owner._rug_active is None, "orphan cohort")
    start = asyncio.Event()
    gate = Recovery(clock,mode,elapsed)
    attempts = {i:[FX["connect"](start)] for i in ORDER}
    body = FX["complete"](ORDER[0]) if payload is None else payload
    attempts[ORDER[0]].append(FX["Reply"](code,body,WIRE["headers"](),gate))
    rec = FX["install"](ns,owner,attempts)
    sources = {"RugCheck detail":"stale count"}
    chosen = [FX["candidate"](i) for i in range(3)]
    task = asyncio.create_task(owner._inspect_batch(chosen,ORDER,135.,sources))
    try:
        await WIRE["dispatch_rounds"]()
        check(sorted(rec.calls)==[0,1,2] and not rec.completed,"initial barrier")
        clock.elapsed = 4
        start.set()
        await WIRE["dispatch_rounds"]()
        check(gate.started and rec.calls[-1]==ORDER[0] and len(rec.calls)==4,
              ("priority or retry count",rec.calls))
        if mode=="cancel":
            check(not task.done(), "cancel stage finished too soon")
            task.cancel()
            await WIRE["dispatch_rounds"]()
        check(task.done(), ("virtual clock did not finish",mode))
        check(gate.interrupted==(mode in ("outer","cancel")), ("interruption",mode))
        check(not rec.errors and not rec.active and rec.tapes==rec.drained and owner._rug_active is None,
              ("unfinished",mode))
        check(owner._rug_retry_blocked, "retry grant was not consumed")
        if mode=="cancel":
            check(task.cancelled() and "RugCheck detail" not in sources, "external cancellation swallowed")
            return {"cancelled": True, "calls":len(rec.calls), "drained":sum(rec.drained.values())}
        rows = await task
        check(rec.tapes==rec.enriched and len(rows)==3, ("enrichment",mode))
        check(all(c.audit_at is None and c.notes==("RugCheck: ConnectTimeout",) for c in rows[1:]),
              "sibling status")
        leader = rows[0]
        status = leader.notes[0].removeprefix("RugCheck: ") if leader.notes else "OK"
        count = int(sources["RugCheck detail"].split()[0])
        check((count==3 if status=="ConnectTimeout" else count==2), ("distinct final count",status,count))
        check((leader.audit_at is not None)==(mode=="success"), ("audit",mode,status))
        check((WIRE["HOST"] in owner.cooldown)==(code in (418,429)), ("host cooldown",mode))
        return dict(final=status, timeouts=count, audits=sum(c.audit_at is not None for c in rows),
                    interrupted=gate.interrupted, calls=len(rec.calls))
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task,return_exceptions=True)


async def exercise(path, verify_revision=False):
    ns,owner = FX["build"](path)
    loop = asyncio.get_running_loop()
    # The private event loop sees only scripted monotonic instants. Timer expiry
    # cancels a suspended in-memory read through Python's own timeout_at.
    original = loop.time
    loop.time = ns["time"].monotonic
    ns["asyncio"].timeout_at = asyncio.timeout_at
    try:
        if verify_revision:
            read_timeout = type("ReadTimeout",(FX["TransportFailure"],),{})
            checked = []
            for datum, t, status in ((TimeoutError(),4.5,"TimeoutError"),
                                     (TimeoutError(),5.125,"ConnectTimeout"),
                                     (read_timeout(),5.125,"ReadTimeout"),
                                     (b"{",5.125,"invalid report")):
                row = await trial(ns,owner,"denial",t,payload=datum)
                check(row["final"] == status, ("additional denial",status,row))
                checked.append(row["final"])
            return checked
        cases = {}
        for mode, instant in (("outer",5.),("exact",5.),("late",5.125),("success",4.75),
                              ("cancel",4.5)):
            cases[mode] = await trial(ns,owner,mode,instant)
        for code in (403,418,429,503):
            for label, instant in (("timely",4.75),("late",5.125)):
                cases[f"{label}_{code}"] = await trial(ns,owner,label,instant,code)
        cases["second_connect"] = await trial(ns,owner,"second_connect",4.5,payload=FX["ConnectTimeout"]())
        cases["bad_json"] = await trial(ns,owner,"bad_json",4.5,payload=b"{")
        check(cases["second_connect"]["timeouts"] == 3 and cases["bad_json"]["final"]=="invalid report",
              "second outcome control")
        masked = [k for k in ("outer","exact","late") if cases[k]["final"]!="ConnectTimeout"]
        lost = [k for k,v in cases.items() if k.startswith(("timely_","late_"))
                and v["final"]!="HTTP "+k.split("_")[1]]
        return dict(cases=cases, masked_connect=masked, changed_status=lost)
    finally:
        loop.time = original


def run(path):
    path = Path(path).resolve()
    if path == BASE:
        check(sha256(path.read_bytes()).hexdigest()==PIN, "original stage changed")
    return asyncio.run(exercise(path))


if __name__ == "__main__":
    print(json.dumps(run(BASE),sort_keys=True))
