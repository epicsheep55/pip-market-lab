"""Exercise the strict final sample and conditional 35ms wait on the sealed source."""
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys


HERE = Path(__file__).resolve().parent
SOURCE = (HERE.parents[1]/"operator/study/release.py").resolve()
PIN = "4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897"


async def check_rows(helpers, module):
    original=module["clocks"].__globals__
    async def probe(margin=50_000, **kwargs):
        return await helpers["probe"](original, frozen=False, wait_us=35_000,
                                      margin_us=margin, **kwargs)
    out={"control":await probe()}
    assert out["control"]["marked"]==[True,True]
    for key in ("mint","macro","audit","sale"):
        out[key]=await probe(near=(key,1),delay=250_000)
        out[key+"_wait"]=await probe(near=(key,1),margin=10_000)
        assert out[key]["review"]==[True,True] and out[key]["marked"]==[False,True]
        assert out[key+"_wait"]["review"]==out[key+"_wait"]["marked"]==[False,True]
    out["alternating"]=await probe(near=("mint",1),alternating=True)
    out["frozen_utc"]=await probe(near=("sale",1),delay=250_000,monotonic_only=True)
    out["last_close"]=await probe(near=("mint",2),delay=250_000)
    out["later_review"]=await probe(near=("mint",2),delay=250_000,late_vote=1)
    out["cycle_cutoff"]=await probe(delay=22_465_000)
    assert out["cycle_cutoff"]["marked"]==[False,False]
    for key in ("alternating","frozen_utc"):
        assert out[key]["marked"]==[False,True]
    for key in ("last_close","later_review"):
        assert out[key]["marked"]==[True,False]
    assert all(item["marked"] == item["final"] for item in out.values())
    for key in ("base","position","index"):
        out[key]=await probe(mismatch=key)
        assert out[key]==dict(rejected_before_assignment=True)
    return out


def verify():
    if not __debug__ or not SOURCE.is_absolute() or sha256(SOURCE.read_bytes()).hexdigest()!=PIN:
        raise RuntimeError("Unknown release or disabled assertions")
    tests=runpy.run_path(str(HERE/"comparison_check.py"))
    tests["alignment"].__globals__.update(SOURCE=SOURCE)
    timing=tests["timing"]()
    assert timing["rollback"]==[False,False]
    allocation=tests["alignment"]()
    assert allocation["sha256"]==PIN and allocation["review_wait_checks"]>0
    helpers=runpy.run_path(str(HERE/"publication.py"))
    with asyncio.Runner() as runner:
        runner.get_loop()
        sys.addaudithook(helpers["isolated"])
        module=runpy.run_path(str(SOURCE))
        ordinal=tests["ordinal"](module)
        out=runner.run(check_rows(helpers,module))
    return dict(source=PIN,ordinal=ordinal,alignment=allocation,timing=timing,publication=out)


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
