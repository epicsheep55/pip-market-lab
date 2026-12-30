"""A separately authorized, single later read. No command-line trigger, retries or timer."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE=Path(__file__).resolve().parent
STAMP="554667b70e804a529269b7e510d6d18084d0ae3dd0f3047522a183e0bc3ac083"
COLLECTOR=runpy.run_path(str(HERE/"collector.py"))


def prior():
    initial=(HERE/"Result.json").read_bytes()
    if sha256(initial).hexdigest()!=STAMP:
        raise ValueError("initial evidence changed")
    return json.loads(initial)


def _check(previous,at_utc):
    now=datetime.fromisoformat(at_utc)
    for key,address in (("halts",COLLECTOR["HALTS"]),("fed",COLLECTOR["FED"])):
        last=previous["feeds"][key]
        if (last["url"]!=address or last["status"]!="read" or last["http"]!=200
                or last["raw_retained"] is not False):
            raise ValueError("unresolved earlier attempt, no follow-on reads")
        seen=datetime.fromisoformat(last["seen_utc"])
        if (now-seen).total_seconds()<60:
            raise ValueError("prior observation too recent")


def _batch(fetch,save):
    result={}
    for key in ("boi","fed","halts"):
        report=COLLECTOR["observe"](key,fetch)
        save(key,report)
        result[key]=report
    return COLLECTOR["report"](result)


def collect_once():
    """One new study only, to be explicitly invoked by the collection owner if permitted.

    Earlier attempts, including partial or refused ones, remain in their own directories.
    The caller must ensure no other client is making requests against the same limits.
    """
    base=HERE/"later"
    if base.is_symlink() or base.resolve()!=base:
        raise ValueError("invalid evidence directory")
    base.mkdir(exist_ok=True)
    prior_result=prior()
    folders=sorted(base.iterdir())
    for idx,folder in enumerate(folders,1):
        if folder.name!=f"study-{idx:06d}" or folder.resolve()!=folder:
            raise ValueError("unexpected earlier study path")
        register=folder/"Result.json"
        if not register.is_file() or register.resolve()!=register:
            raise ValueError("earlier study interrupted")
        prior_result=json.loads(register.read_bytes())
    reader=COLLECTOR["module"]("transport.py")
    _check(prior_result,reader["now"]())
    # mkdir is exclusive. Contending callers cannot both start this study.
    target=base/f"study-{len(folders)+1:06d}"
    target.mkdir(exist_ok=False)
    def save(key,data):
        with (target/(key+".json")).open("xb") as dst:
            dst.write(COLLECTOR["wire"](data))
    report=_batch(reader["fetch"],save)
    save("Result",report)
    return report


def replay():
    """Load the first retained observations only. No HTTP code is invoked."""
    observed=prior()
    rows={k:json.loads((HERE/"first"/(k+".json")).read_bytes()) for k in ("boi","fed","halts")}
    if COLLECTOR["report"](rows)!=observed:
        raise ValueError("observation mismatch")
    return observed
