"""Final source replay using the prior test fixtures without changing study source."""
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
SOURCE = (HERE.parents[1]/"operator/study/comparison.py").resolve()


def alignment():
    helpers = runpy.run_path(str(HERE/"overlap/compare_check.py"))
    original = helpers["LOCAL"]["ROOT"]
    delays = []

    class Files:
        def __truediv__(self, name):
            return SOURCE if name == "operator/study/compare.py" else original/name

    async def synthetic_delay(duration):
        assert duration==.004 or (SOURCE.name=="release.py" and duration==.035)
        delays.append(duration)

    def fixture_namespace(**values):
        if "timeout" in values:
            values["sleep"] = synthetic_delay
        return SimpleNamespace(**values)

    helpers["LOCAL"]["ROOT"] = Files()
    helpers["simulate"].__globals__["NS"] = fixture_namespace
    results = helpers["verify"]()
    assert len(delays)>=12
    assert results["boolean_retained_ordinal_assigned"] == 0
    for outcome in ("early","cutoff","late"):
        edge = results["review_edges"][outcome]
        assert edge == {"reader_error":None,"assigned":0,"stored_refusals":2},edge
    results["offline_cadence_checks"] = delays.count(.004)
    results["review_wait_checks"] = delays.count(.035)
    return results


def timing():
    harness=runpy.run_path(str(HERE/"critic/compare_check.py"))
    harness["setup"].__globals__.update(SOURCE=SOURCE,PIN=sha256(SOURCE.read_bytes()).hexdigest())
    e=harness["setup"]()
    at=harness["at"]
    run=harness["H"]
    timings=run["matrix"](e,True)
    assert sum(timings.values())==184
    batches={k:run["batch"](e,k)[0] for k in ("control","cycle","age")}
    assert batches == dict(control=[True,True],cycle=[False,False],age=[False,False])
    edge=[harness["final"](e,at(999.375),(999.375,at(999.375)[1]),
                           (999375000,999500000000+delta),cap=999.5) for delta in (0,1)]
    assert edge==[True,False]
    reversals=[
        (at(999.875),(1000.125,999900000000),at(999.9375)),
        ((999999998,999999998000),(1000.,999999998500),(999999999,999999999000))]
    saved=json.loads((HERE/"first/boundary.json").read_bytes())
    old=dict(e,final_loop=compile(saved["final_loop"],"old bin","exec"))
    old_results=[harness["final"](old,*args) for args in reversals]
    assert old_results==[False,True]
    observed=[harness["final"](e,*args) for args in reversals]
    return dict(timings=timings,batches=batches,carried_expiry=edge,
                before_rollback=old_results,rollback=observed)


def ordinal(module):
    class Static:
        def __init__(self):
            self.value = 1_000_000_000
        def read(self):
            return self.value, self.value*1000

    clock = Static()
    fence_cls=module["Fence"]
    with patch.dict(fence_cls.begin.__globals__,{"clocks":clock.read}):
        f=fence_cls(None,clock.value,clock.value+1_800_000_000,HERE,offline=True)
        f.begin(1)
        try:
            f.begin(2)
        except ValueError:
            pass
        else:
            raise AssertionError("same time accepted twice")
        clean=fence_cls(None,clock.value,clock.value+1_800_000_000,HERE,offline=True)
        clean.begin(1)
        clock.value+=1
        clean.begin(2)
        assert clean.position==2
    return dict(same=False,next_microsecond=True)


def verify():
    if not __debug__ or not SOURCE.is_absolute():
        raise RuntimeError("Assertions and absolute path required")
    actual = sha256(SOURCE.read_bytes()).hexdigest()
    allocation=alignment()
    assert allocation["sha256"]==actual
    limits=timing()
    check=runpy.run_path(str(HERE/"compare_check.py"))["check"]
    helpers=runpy.run_path(str(HERE/"publication.py"))
    with asyncio.Runner() as runner:
        runner.get_loop()
        sys.addaudithook(helpers["isolated"])
        module=runpy.run_path(str(SOURCE))
        stamp=ordinal(module)
        replay=runner.run(check(helpers,module))
    assert actual==sha256(SOURCE.read_bytes()).hexdigest()
    return dict(source=actual,ordinal=stamp,timing=limits,alignment=allocation,publication=replay)


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
