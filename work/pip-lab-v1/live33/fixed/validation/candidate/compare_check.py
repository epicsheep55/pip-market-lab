"""Revisit the two-row counterexamples on the operator's final source, in a child."""
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys


HERE = Path(__file__).resolve().parent
SOURCE = (HERE.parents[1]/"operator/study/compare.py").resolve()
EXPECTED = "2c96a1730d6f31cc045b671af98d969df0f8154140783ade3d3722bed3aa6ec4"


async def check(helpers, module):
    c = await helpers["revised"](module)
    c["index"] = await helpers["probe"](module["clocks"].__globals__,mismatch="index",frozen=False)
    assert c["control"]["marked"] == [True,True]
    for name in ("mint","macro","sale","audit","frozen_utc","alternating"):
        assert c[name]["review"] == [True,True]
        assert c[name]["marked"] == c[name]["final"] == [False,True],(name,c[name])
    for name in ("last_close","later_review"):
        assert c[name]["marked"] == c[name]["final"] == [True,False], (name,c[name])
    assert c["later_review"]["review"] == [True,False]
    assert c["last_close"]["review"] == [True,True]
    assert c["cycle_cutoff"]["marked"] == c["cycle_cutoff"]["final"] == [False,False]
    for name in ("base","index","position"):
        assert c[name] == dict(rejected_before_assignment=True), (name,c[name])
    return c


def verify():
    if not __debug__ or not SOURCE.is_absolute() or sha256(SOURCE.read_bytes()).hexdigest()!=EXPECTED:
        raise RuntimeError("Unexpected study source or disabled assertions")
    helpers = runpy.run_path(str(HERE/"publication.py"))
    with asyncio.Runner() as runner:
        runner.get_loop()
        sys.addaudithook(helpers["isolated"])
        module = runpy.run_path(str(SOURCE))
        return runner.run(check(helpers,module))


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
