"""Check dispatcher behavior only. No approved study verifier is executed here."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout, redirect_stderr
from hashlib import sha256
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import ast
import json
import os
import re
import runpy
import subprocess
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
RUNNER = HERE.parent/"operator"/"run.py"
PIN = "e33f13fa168df8697bbc08da5320cfe2c090bd8f5cc76489099571cbaa2cb34f"
PROBE = "d31b009091e2700be836cabe290aefb0fef8470b39a1d5268f822092298704b3"
COUNTS = dict(stocks=6,news=10,crypto=4,property=2,income=4,lab=2,teams=5)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def verify_sources():
    assert digest(RUNNER) == PIN and digest(HERE/"probe.py") == PROBE
    tree = ast.parse(RUNNER.read_bytes())
    table, = [a.value for a in tree.body if isinstance(a,ast.Assign)
              and isinstance(a.targets[0],ast.Name) and a.targets[0].id == "GROUPS"]
    assert len(table.keys) == len(COUNTS) and sum(len(v.keys) for v in table.values) == 33
    manifest = ast.literal_eval(table)
    assert {k:len(v) for k,v in manifest.items()} == COUNTS
    paths, hashes, physical = set(), set(), set()
    for jobs in manifest.values():
        for name, pin in jobs.items():
            target = LAB/name
            assert re.fullmatch(r"(?:desks33|world33|news33)/(?:[a-z0-9_]+/)+[a-z0-9_]+\.py",name)
            assert target.is_file() and target.resolve() == target and target.resolve().is_relative_to(LAB)
            assert digest(target) == pin and "__main__" in target.read_text(encoding="utf8")
            info = target.stat()
            paths.add(name.lower())
            hashes.add(pin)
            physical.add((info.st_dev,info.st_ino))
    assert len(paths) == len(hashes) == len(physical) == 33
    runner = runpy.run_path(str(RUNNER))
    assert runner["GROUPS"] == manifest and set(runner["SNAPSHOT"]) == set(COUNTS)
    return runner["main"].__globals__


class Pool(ThreadPoolExecutor):
    batches = []
    def __init__(self, max_workers):
        assert 1 <= max_workers <= 4
        self.limit = max_workers
        super().__init__(max_workers)

    def map(self, fn, values):
        jobs = list(values)
        assert self.limit == min(4,len(jobs))
        self.batches.append([job[:2] for job in jobs])
        return super().map(fn,jobs)


def simulate(ns):
    invoked = []
    blocked = {}

    def fake_run(argv, **options):
        # No child launch. Verify the precise arguments the real launcher would see.
        executable, b, i, s, c, code, name, h = argv
        assert [executable,b,i,s,c,code] == [sys.executable,"-B","-I","-S","-c",ns["CHILD"]]
        relative = Path(name).relative_to(LAB).as_posix()
        assert any(jobs.get(relative)==h for jobs in ns["GROUPS"].values())
        assert options["timeout"]==150 and options["check"] is False and options["cwd"]==LAB
        assert all(options[t] == subprocess.DEVNULL for t in ("stdin","stdout","stderr"))
        assert not options.get("shell") and options["creationflags"]==getattr(subprocess,"CREATE_NO_WINDOW",0)
        assert set(options["env"]) <= {"SystemRoot","WINDIR","TEMP","TMP"}
        invoked.append(relative)
        result = blocked.get(relative,0)
        if isinstance(result,BaseException):
            raise result
        return SimpleNamespace(returncode=result)

    def cli(*args):
        out, err = StringIO(),StringIO()
        with patch.object(sys,"argv",[str(RUNNER),*args]),redirect_stdout(out),redirect_stderr(err):
            try:
                code = ns["main"]()
            except SystemExit as e:
                code = e.code
        return code, out.getvalue(), err.getvalue()

    def inspect(result, areas, failures):
        assert result["research_only"] is True and result["live_authority"] is False
        assert result["orders"]==0 and result["snapshot"]=="2026-12-30"
        assert result["total"]==sum(COUNTS[a] for a in areas)
        assert result["verified"]==result["total"]-len(failures)
        assert result["areas"]=={a:COUNTS[a] for a in areas}
        assert len(result["failures"]) == len(failures)
        assert {item["check"] for item in result["failures"]}==set(failures)
        assert all(f["verified"] is False and f["reason"] for f in result["failures"])
        assert result["findings"]==({} if failures else {a:ns["SNAPSHOT"][a] for a in areas})

    groups = ns["GROUPS"]
    all_names = [f for jobs in groups.values() for f in jobs]
    with patch.dict(ns,{"ThreadPoolExecutor":Pool}),patch.object(subprocess,"run",fake_run):
        for area in ["all",*COUNTS]:
            requested = list(COUNTS) if area=="all" else [area]
            invoked.clear()
            status, raw, err = cli(*([] if area=="all" else [area]),"--json")
            assert status==0 and not err
            inspect(json.loads(raw),requested,[])
            assert Counter(invoked) == Counter(name for a in requested for name in groups[a])
            assert [a for a,f in Pool.batches[-1][:len(requested)]] == requested
        invoked.clear()
        for args in (("unknown",), ("stocks","news"), ("--j",), ("../property",), ("STOCKS",)):
            status, out, err = cli(*args)
            assert status == 2 and not out and err
        for choice in (None, "unavailable", "", [], False):
            try:
                ns["replay"](choice)
            except ValueError:
                pass
            else:
                raise AssertionError("Unknown group accepted")
        assert not invoked
        for settings in ({"isolated":0},{"no_site":0},{"optimize":1},{"dont_write_bytecode":False},
                         {"version_info":(3,11)}):
            proxy = SimpleNamespace(version_info=settings.get("version_info",(3,12)),
                flags=SimpleNamespace(**(dict(isolated=1,no_site=1,optimize=0) |
                     {k:v for k,v in settings.items() if k in ("isolated","no_site","optimize")})),
                dont_write_bytecode=settings.get("dont_write_bytecode",True))
            with patch.dict(ns,{"sys":proxy}):
                code, out, err = cli("--json")
                assert isinstance(code,str) and "3.12" in code and not out and not err
        assert not invoked
        first, middle, last = all_names[0], all_names[16], all_names[-1]
        blocked.update({first:17, middle:subprocess.TimeoutExpired("stub",150), last:OSError("private-marker")})
        status, raw, err = cli("all","--json")
        assert status==1 and not err and "private-marker" not in raw
        inspect(json.loads(raw),list(COUNTS),blocked)
        assert Counter(invoked)==Counter(all_names)
        invoked.clear()
        code, text, err = cli("stocks")
        assert code==1 and not err and first in text and "5/6" in text
        assert all(summary not in text for summary in ns["SNAPSHOT"].values())
        assert Counter(invoked)==Counter(groups["stocks"].keys())
        code, text, err = cli("income")
        assert code==0 and not err and ns["SNAPSHOT"]["income"] in text
        assert all(s not in text for a,s in ns["SNAPSHOT"].items() if a != "income")
        blocked.clear()
        blocked[first] = RuntimeError("unexpected probe condition")
        output, errors = StringIO(),StringIO()
        with patch.object(sys,"argv",[str(RUNNER),"stocks","--json"]),redirect_stdout(output),redirect_stderr(errors):
            try:
                ns["main"]()
            except RuntimeError:
                pass
            else:
                raise AssertionError("Unexpected launch exception was lost")
        assert not output.getvalue() and not errors.getvalue()
        blocked.clear()
        for failed in all_names:
            blocked[failed] = 1
            result = ns["replay"]()
            inspect(result,list(COUNTS),blocked)
            blocked.clear()
        # Change only the isolated in-memory reference. Do not touch the saved file.
        for alias, pin in ((first,"0"*64),("desks33/runner_qa/unavailable_entry.py","0"*64)):
            jobs = {k:dict(v) for k,v in groups.items()}
            del jobs["stocks"][first]
            jobs["stocks"][alias] = pin
            invoked.clear()
            with patch.dict(ns,{"GROUPS":jobs}):
                result = ns["replay"]("stocks")
                inspect(result,["stocks"],[alias])
                assert result["failures"][0]["reason"] == "source changed or unavailable"
                assert alias not in invoked and len(invoked)==5
        invoked.clear()
        jobs = {a:dict(v) for a,v in groups.items()}
        jobs["news"][first] = jobs["stocks"][first]
        with patch.dict(ns,{"GROUPS":jobs}):
            try:
                ns["replay"]()
            except ValueError:
                pass
            else:
                raise AssertionError("Duplicate entry dispatched")
        assert not invoked
    return dict(successful_selections=8, single_failure_positions=33, concurrent_faults=3,
                unexpected_launch_exception="propagates_before_output",
                invalid_selections=10, invalid_modes=5, changed_or_missing=2, duplicate_held=True)


def check():
    if sys.version_info[:2]!=(3,12) or not (sys.flags.isolated and sys.flags.no_site
                                          and sys.dont_write_bytecode and __debug__):
        raise SystemExit("Use Python 3.12 -B -I -S")
    ns = verify_sources()
    with patch.dict(os.environ, {"RUNNER_QA_PRIVATE_MARKER":"discard"}):
        simulated = simulate(ns)
        # The single child is this review's inert, pinned audit-event probe.
        probe = (HERE/"probe.py").relative_to(LAB).as_posix()
        receipt = ns["review"](("probe",probe,PROBE))
        assert receipt["verified"] is True, receipt
    summary = json.loads((RUNNER.parent/"StockReview.json").read_bytes())["summary"]
    gaps = json.loads((HERE.parent/"follow"/"Gaps.json").read_bytes())["observations"]
    team = json.loads((RUNNER.parent/"Team.json").read_bytes())
    assert len(gaps)==summary["listings"]==20 and all(x["pair"] is None for x in gaps)
    assert len([x for x in gaps if x["state"]=="gap"])==10
    assert len([x for x in gaps if x["state"]=="gap" and x["stage"]=="investigate"])==1
    assert summary["stages"]["risk_hold"]==4 and summary["stages"]["archive"]==6
    assert (summary["company_events"],summary["market"],summary["timed"])==(22,2,5)
    assert (team["agents"],team["teams"])==(33,11)
    assert digest(RUNNER)==PIN
    return dict(runner=PIN, groups=COUNTS, approved_entry_digests=33, simulations=simulated,
                audit_events_blocked=25, inert_probe_children=1, study_jobs_executed=0,
                live_authority=False, orders=0, research_only=True)


if __name__ == "__main__":
    print(json.dumps(check(),sort_keys=True))
