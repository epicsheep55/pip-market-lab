"""Pure offline challenge for the PIP-463 host gate. No provider calls or waits."""
from itertools import permutations
import json
from math import isfinite
from pathlib import Path
from runpy import run_path


ORDER = (42, 7, 11)
CONNECT = "ConnectTimeout"


def check(ok, context):
    if not ok:
        raise AssertionError(context)


def rejected(fn):
    try:
        fn()
    except ValueError:
        return True
    return False


def statuses_from_fetch():
    fixture = run_path(str(Path(__file__).with_name("outages.py")))
    ns = fixture["extract"]()
    names = ("ConnectTimeout","ReadTimeout","PoolTimeout","ConnectError","TimeoutError")
    target = ns["RUG"]+"/"+fixture["MINT"]+"/report"
    for name in names:
        error = TimeoutError if name=="TimeoutError" else type(name,(ns["httpx"].HTTPError,),{})
        f = fixture["Fixture"](ns,[error()])
        reply = fixture["run_now"](f._fetch(target,600))
        check(reply == (None,None,name) and f.client.calls == 1 and not f.cooldown,
              ("exception identity",name,reply))
    return len(names)


def cohort(g, statuses, start=100.0, cutoff=140.0):
    r = g.begin(ORDER, start, cutoff)
    for i, status in zip(ORDER, statuses, strict=True):
        r.record(i, status)
    return r


def grant(r, now, end, cooldown=0):
    seconds = r.claim(ORDER[0], now, cooldown)
    check(type(seconds) in (int,float) and isfinite(seconds) and 0 < seconds <= end-now,
          ("bad allowance", now, end, seconds))
    return seconds


def run():
    Gate = run_path(str(Path(__file__).resolve().parents[1] / "recovery.py"))["Gate"]
    success = (CONNECT,"OK",CONNECT)
    matrix = 0
    for statuses in (success,(CONNECT,)*3):
        for completed in permutations(ORDER):
            for requested in permutations(ORDER):
                g = Gate()
                r = g.begin(ORDER,100.0,140.0)
                for n, i in enumerate(completed):
                    r.record(i, statuses[ORDER.index(i)])
                    if n < 2:
                        check(r.claim(42,103.0,0) == 0, ("early claim",completed,i))
                for i in requested:
                    if i == 42:
                        grant(r,104.0,105.0)
                    else:
                        check(r.claim(i,104.0,0) == 0, ("priority",completed,requested))
                check(r.claim(42,104.1,0) == 0, "double retry")
                r.finish()
                check(g.blocked, "claim did not block")
                matrix += 1

    excluded = ("HTTP 429", "HTTP 418", "HTTP 403", "HTTP 500", "HTTP 502", "HTTP 503",
                "invalid report", "cooldown", "stale", "ReadTimeout", "PoolTimeout",
                "TimeoutError", "ConnectTimeout ", "ConnectError", "oversized")
    for s in excluded:
        for i in range(3):
            statuses = [CONNECT]*3
            statuses[i] = s
            r = cohort(Gate(), statuses)
            check(r.claim(42,104.0,0) == 0, ("status", s,i))
            r.finish()
    r = cohort(Gate(), ("OK",CONNECT,CONNECT))
    check(all(r.claim(i,104.0,0) == 0 for i in ORDER), "priority candidate already passed")
    r.finish()

    times = ((105.0,140.0,0), (105.01,140.0,0), (104.0,104.0,0), (104.1,104.0,0),
             (104.0,120.0,104.01), (99.0,140.0,0), (104.0,140.0,float("nan")),
             (float("inf"),140.0,0), (True,140.0,0))
    for now, end, cool in times:
        r = cohort(Gate(), success, cutoff=end)
        check(r.claim(42,now,cool) == 0, ("time bound",now,end,cool))
        r.finish()
    r = cohort(Gate(),success,cutoff=104.75)
    check(r.claim(99,104.0,0) == 0, "unknown claimant")
    allowance = grant(r,104.0,104.75,104.0)
    r.finish()
    r = cohort(Gate(),success)
    grant(r,104.999999,105.0)
    r.finish()

    g = Gate()
    cancelled = g.begin(ORDER,100.0,140.0)
    cancelled.record(42, CONNECT)
    for i,status in ((42,"OK"),(7,""),(999,"OK"),(True,"OK"),(7,None)):
        try:
            cancelled.record(i,status)
        except ValueError:
            continue
        raise AssertionError(("unexpected record accepted",i,status))
    check(rejected(lambda: g.begin(ORDER,101.0,140.0)), "overlapping gate")
    cancelled.finish()
    check(not g.blocked, "unused cohort blocked")
    check(rejected(lambda: cancelled.claim(42,104.0,0)), "claim after release")
    r = cohort(g,success)
    grant(r,104.0,105.0)
    r.finish()
    check(g.blocked, "first-round sibling OK cleared a claimed retry")
    again = cohort(g,(CONNECT,)*3,200.0,240.0)
    check(again.claim(42,204.0,0) == 0, "persistent outage retried")
    again.finish()
    check(g.blocked, "blocked flag lost on subsequent failure")
    cancelled = g.begin(ORDER,250.0,275.0)
    cancelled.record(7,"OK")
    cancelled.finish()
    check(g.blocked, "partial ordinary result rearmed a blocked host")
    ordinary = cohort(g,("OK",)*3,300.0,340.0)
    ordinary.finish()
    check(not g.blocked, "ordinary recovery did not clear gate")
    final = cohort(g,(CONNECT,)*3,400.0,440.0)
    grant(final,404.0,405.0)
    final.finish()
    check(g.blocked, "claim after recovery did not re-arm block")
    return dict(order_permutations=matrix, mixed_denials=3*len(excluded)+1,
                fetch_exception_names=statuses_from_fetch(), malformed_record_rejections=5,
                clock_denials=len(times), seconds_at_cutoff=allowance, overlap_rejected=True,
                incomplete_released=True, rearmed_after_ordinary_success=True)


if __name__ == "__main__":
    print(json.dumps(run(),sort_keys=True))
