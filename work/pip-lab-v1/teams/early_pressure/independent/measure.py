"""Add two requested partitions to the frozen replay without changing the ranking."""
from collections import Counter
from datetime import UTC,datetime
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import reconstruct as core
from pricing import observation,group


def extra(selection,priced):
    values=original(selection,priced)
    rows={key:observation(path) for key,path in priced.items()}
    left={p.key for p in selection.top["activity"]}
    right={p.key for p in selection.top["pressure"]}
    shared=[p for p in selection.eligible if p.key in left&right]
    outside=[p for p in selection.eligible if p.key not in left|right]
    values["shared"]=group(shared,rows)
    values["outside_both"]=group(outside,rows)
    for metric in ("ten","double"):
        for state in ("witness","below","unknown"):
            core.require(values["eligible"][metric][state]==values["activity"][metric][state]
                         +values["pressure"][metric][state]-values["shared"][metric][state]
                         +values["outside_both"][metric][state],"Overlapping groups")
    values["quality"]={name:[dict(Counter(v if isinstance(v,str) else "valid" for v in p.tape))
                             for p in top] for name,top in selection.top.items()}
    return values


def lock(mode):
    baseline=core.freeze()
    inputs={name:core.sha(HERE/name) for name in ("measure.py","Groups.md","Freeze.json")}
    core.require(inputs["Freeze.json"]==baseline,"Baseline changed")
    target=HERE/"Grouping.json"
    if mode=="freeze" and not target.exists():
        core.archive(target.name,dict(utc=datetime.now(UTC).isoformat(),inputs=inputs))
    core.require(core.load(target)["inputs"]==inputs,"Grouping source changed")
    return core.sha(target)


if __name__=="__main__":
    try:
        mode=sys.argv[1]
        baseline=lock(mode)
        if mode=="freeze":
            print("Partition receipt",baseline)
        else:
            original=core.describe
            core.describe=extra
            core.run(mode)
            core.require(baseline==lock(mode),"Grouping input changed")
            print("Measured",mode,core.sha(HERE/(mode+".json")))
    except Exception as error:
        print("Stopped",type(error).__name__)
        trail=error.__traceback__
        while trail:
            print(Path(trail.tb_frame.f_code.co_filename).name,trail.tb_lineno)
            trail=trail.tb_next
        raise SystemExit(1)
