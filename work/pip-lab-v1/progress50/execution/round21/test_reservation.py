"""Foreground fault injection on two temporary fixture files and one memory holder."""
from contextlib import contextmanager
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
assert __debug__ and sys.version_info[:2] == (3,12) and sys.dont_write_bytecode
assert sys.flags.isolated and sys.flags.no_site
sys.path.insert(0,str(HERE))
import reservation as a
sys.path.pop(0)
sys.path.insert(0,str(HERE.parent/"round5"))
from test_journal import fixture
sys.path.pop(0)
BUY, GAIN, LABEL = fixture(), fixture(True), "weekly"


class Interrupted(Exception):
    pass


@contextmanager
def stop_at(point):
    """Inject only in this single test process. Keep SQLite's real transaction behavior."""
    original = a.r.transaction
    @contextmanager
    def injected(files):
        with original(files) as (db, ids):
            if point == "before first insert":
                raise Interrupted
            class Probe:
                def execute(self, sql, *args):
                    result = db.execute(sql, *args)
                    if (point == "after first insert" and sql.startswith("INSERT INTO events")
                            or point == "after both inserts" and sql.startswith("INSERT INTO witness.")):
                        raise Interrupted
                    return result
            yield Probe(), ids
        if point == "after local commit":
            raise Interrupted
    a.r.transaction = injected
    try:
        yield
    except Interrupted:
        pass
    else:
        raise AssertionError("planned interruption did not occur")
    finally:
        a.r.transaction = original


def blocked(fn,*args):
    try:
        fn(*args)
    except (a.Conflict,a.Reused):
        return
    raise AssertionError("unexpected acceptance "+fn.__name__)


def case(stage,point):
    with tempfile.TemporaryDirectory(dir=HERE) as folder:
        root = Path(folder).resolve()
        assert root.parent == HERE
        b = a.r.issue(root)
        paths = a.r.paths(root)
        def local():
            return tuple(f.read_bytes() for f in paths)
        def simulate(images):
            for f,data in zip(paths,images,strict=True):
                assert f.resolve().parent==root
                f.write_bytes(data)
        first = a.snapshot(b)
        h = a.Holder(first)
        sale = stage != "purchase"
        if sale:
            k = a.reserve(b,h,first,LABEL,BUY)
            a.apply(b,h,k)
            a.confirm(b,h,k,a.snapshot(b))
        accepted, before = h.accepted, local()
        raw = (GAIN if stage=="gain" else None) if sale else BUY
        blocked(a.reserve,b,None,accepted,LABEL,raw,sale)
        blocked(a.reserve,b,h,None,LABEL,raw,sale)
        key = a.reserve(b,h,accepted,LABEL,raw,sale)
        assert local()==before and h.pending==key
        def still_blocked():
            original = local()
            blocked(a.read,b,h,accepted)
            blocked(a.apply,b,h,key)
            blocked(a.reserve,b,h,accepted,"other",BUY)
            blocked(a.reserve,b,h,accepted,LABEL,GAIN,True)
            blocked(a.confirm,b,h,key,None)
            blocked(a.confirm,b,h,key,accepted)
            assert h.pending==key and h.accepted==accepted and local()==original

        blocked(a.read,b,h,accepted)
        blocked(a.apply,b,None,key)
        blocked(a.read,b,None,accepted)
        blocked(a.confirm,b,h,key,accepted)
        with stop_at(point):
            a.apply(b,h,key)
        still_blocked()
        if point!="after local commit":
            assert a.snapshot(b)==accepted and local()==before
            return

        # Candidate exists, but losing the local change must not clear the reservation.
        candidate, committed = a.snapshot(b), local()
        assert candidate!=accepted
        blocked(a.confirm,b,None,key,candidate)
        simulate(before)
        still_blocked()
        blocked(a.confirm,b,h,key,candidate)
        # An alternate local history of the same length cannot reconcile either.
        if sale:
            a.r.exit_attempt(b,LABEL,None if stage=="gain" else GAIN)
        else:
            a.r.enter(b,"other",BUY)
        blocked(a.confirm,b,h,key,a.snapshot(b))
        blocked(a.confirm,b,h,key,candidate)
        still_blocked()
        simulate(committed)
        with stop_at("after local commit"):
            a.confirm(b,h,key,candidate)
        still_blocked()
        final = a.confirm(b,h,key,candidate)
        result = a.read(b,h,final)
        assert h.pending is None and final==candidate and result["debit"]==610610000
        assert result["credit"]==(615483900 if stage=="gain" else None)
        assert result["state"]==dict(purchase="pending",gain="fixture only",missing="unresolved")[stage]
        blocked(a.confirm,b,h,key,candidate)
        blocked(a.reserve,b,h,final,"other",BUY)
        if sale:
            blocked(a.reserve,b,h,final,LABEL,GAIN,True)
        simulate(before)
        blocked(a.read,b,h,final)
        blocked(a.reserve,b,h,final,LABEL,raw,sale)
        assert h.pending is None and h.accepted==final


if __name__=="__main__":
    assert sys.argv[1:] in ([],["--record"])
    stages = ["purchase","gain","missing"]
    points = ["before first insert","after first insert","after both inserts","after local commit"]
    checks = []
    for stage in stages:
        for point in points:
            case(stage,point)
            checks.append([stage,point])
    reconciled = sum(point=="after local commit" for stage,point in checks)
    result = dict(passed=len(checks),checks=checks,synthetic_only=True,unseen=0,
                  blocked_before_commit=len(checks)-reconciled,reconciled_original_after_commit=reconciled)
    path = HERE/"Checks.json"
    data = (json.dumps(result,indent=2)+"\n").encode()
    if sys.argv[1:]:
        with path.open("xb") as out:
            out.write(data)
    if path.exists():
        assert data==path.read_bytes()
    print(data.decode())
