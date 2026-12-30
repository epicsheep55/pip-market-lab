"""Third copy revision. Synthetic folders and nine pinned helper definitions only."""
import ast
from collections import Counter
import dis
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[2] / "operator" / "deploy_files3.py"
PIN = "0538462e4c81738595d9dad188557279cd3c42c2f44371649936f462428e0686"
NAMES = ("a.dat", "b.dat", "c.dat")
OLD = {k: ("old-" + k).encode() for k in NAMES[:2]}
NEW = {k: ("new-" + k).encode() for k in NAMES}


class Interrupt(BaseException):
    pass


class SecondInterrupt(BaseException):
    pass


def helpers():
    src = SOURCE.read_bytes()
    assert hashlib.sha256(src).hexdigest() == PIN
    names = {"check", "sha", "blob", "ident", "displace", "replace_file", "restore", "keep", "apply"}
    nodes = [n for n in ast.parse(src).body if type(n) is ast.FunctionDef and n.name in names]
    assert {n.name for n in nodes} == names and len(nodes) == len(names)
    line, = [i for i, t in enumerate(src.decode().splitlines(), 1) if "item['prior']=displace(" in t]
    return compile(ast.Module(body=nodes, type_ignores=[]), "isolated-copy-only", "exec"), line


def hashes(contents):
    return {k: hashlib.sha256(v).hexdigest() for k, v in contents.items()}


def exercise(code, line, fault):
    root = Path(tempfile.mkdtemp(prefix="copy3-", dir=HERE)).resolve()
    assert root.name.startswith("copy3-") and root.parent == HERE
    src, stage, back, archive = (root / n for n in ("src", "new", "saved", "release-evidence"))
    tracked = set()
    for place, data in ((src, OLD), (stage, NEW), (back, OLD)):
        place.mkdir()
        assert place.resolve().parent == root
        for k, value in data.items():
            p = place / k
            with p.open("xb") as stream:
                stream.write(value)
            tracked.add(p)
    identities = {k: (src / k).stat().st_ino for k in OLD}
    hits, attempts, checks = [], Counter(), []

    def contents():
        return {k: (src / k).read_bytes() for k in NAMES if (src / k).is_file()}

    def verify_bytes(place, expected):
        assert place == src and expected in (hashes(OLD), hashes(NEW))
        valid = hashes(contents()) == expected
        checks.append(("old" if expected == hashes(OLD) else "new") + ("-ok" if valid else "-failed"))
        if not valid:
            raise RuntimeError("incomplete source")

    def temporary(*args, **kwargs):
        assert kwargs["dir"] == src and kwargs["prefix"] in [n + ".new-" for n in NAMES]
        f = tempfile.NamedTemporaryFile(*args, **kwargs)
        tracked.add(Path(f.name))
        return f

    def sync(fd):
        attempts["flush"] += 1
        if fault == "temp_flush" and attempts["flush"] == 2:
            hits.append(fault)
            raise OSError("synthetic flush failure")
        os.fsync(fd)

    def rename(p, q):
        assert p in tracked and p.resolve().parent == src
        assert q.resolve().parent in (src, archive) and not q.exists()
        tracked.add(q)
        if q.parent == archive:
            if fault == "archive" and not hits:
                hits.append(fault)
                raise PermissionError("synthetic evidence move failure")
            os.rename(p, q)
            return
        key = p.name if p.name in NAMES else q.name
        assert key in NAMES
        step = (("out_old" if p.read_bytes() == OLD.get(key) else "out_new")
                if p.name == key else ("install" if ".new-" in p.name else "restore"))
        attempts[step + "/" + key] += 1
        if fault == "before_" + step + "/" + key:
            hits.append(fault)
            raise Interrupt()
        if key == "b.dat":
            if step == "restore" and (fault == "persistent_missing" or
                    (fault in ("transient_missing", "compensation_failed") and
                     attempts["restore/b.dat"] == 1)):
                hits.append("restore_denied")
                raise PermissionError("synthetic restore failure")
            if step == "out_new" and fault == "persistent_present":
                hits.append("displacement_denied")
                raise PermissionError("synthetic rollback displacement failure")
            if step == "out_new" and fault == "second_interrupt":
                hits.append(fault)
                raise SecondInterrupt()
        os.rename(p, q)
        if (fault == "after_" + step + "/" + key or
                (fault == "compensation_failed" and step == "out_old" and key == "b.dat")):
            hits.append("after_" + step + "/" + key)
            raise Interrupt()
        if fault == "after_restore" and step == "restore" and key == "b.dat":
            hits.append(fault)
            raise OSError("original published before exception")

    def confirm():
        if fault in ("postcheck", "transient_missing", "persistent_missing", "persistent_present",
                     "after_restore", "second_interrupt"):
            hits.append("postcheck")
            raise Interrupt()

    try:
        env = dict(HERE=root, SRC=src, STAGE=stage, BACK=back, FILES=NAMES, old=hashes(OLD),
                   new=hashes(NEW), Path=Path, hashlib=hashlib, verify=verify_bytes,
                   time=SimpleNamespace(sleep=lambda _: None),
                   tempfile=SimpleNamespace(NamedTemporaryFile=temporary),
                   os=SimpleNamespace(name=os.name, fsync=sync, rename=rename, urandom=os.urandom))
        exec(code, env)
        replace = env["replace_file"].__code__
        # Interrupt the real bytecode at the assignment, after displace has
        # returned successfully. In particular this does not raise inside rename.
        offset, = [op.offset for op in dis.get_instructions(replace)
                   if op.opname == "STORE_SUBSCR" and op.positions.lineno == line]

        def trace(frame, event, arg):
            if frame.f_code is not replace:
                return None
            frame.f_trace_opcodes = True
            if event == "opcode" and frame.f_lasti == offset and frame.f_locals["k"] == "b.dat":
                assert "prior" not in frame.f_locals["item"] and not (src / "b.dat").exists()
                hits.append("before_prior_record")
                raise Interrupt()
            return trace

        outcome = "success"
        pinpoint = fault == "before_prior_record"
        self_frame = sys._getframe()
        saved_trace, saved_opcodes = sys.gettrace(), self_frame.f_trace_opcodes
        try:
            if pinpoint:
                self_frame.f_trace_opcodes = True
                sys.settrace(trace)
            env["apply"](confirm)
        except (Interrupt, SecondInterrupt, RuntimeError, OSError) as exc:
            outcome = type(exc).__name__
        finally:
            if pinpoint:
                sys.settrace(saved_trace)
                self_frame.f_trace_opcodes = saved_opcodes
        current = contents()
        assert all(v in (OLD.get(k), NEW.get(k)) for k, v in current.items())
        assert all((back / k).read_bytes() == v for k, v in OLD.items())
        for k in OLD:
            if current.get(k) == OLD[k]:
                assert (src / k).stat().st_ino == identities[k]
        displaced = [p for p in tracked if p.parent == src and p.exists() and ".pending-" in p.name]
        temps = [p for p in tracked if p.parent == src and p.exists() and ".new-" in p.name]
        original_pending = sorted(k for k, v in OLD.items() if any(
            p.read_bytes() == v and p.stat().st_ino == identities[k] for p in displaced))
        return dict(raised=outcome, hits=hits, checks=checks,
                    old=current == OLD, new=current == NEW, retained_backup_matches=True,
                    missing=[k for k in OLD if k not in current],
                    still_new=[k for k in current if current[k] == NEW[k]],
                    prior_pending=original_pending, pending_count=len(displaced), temp_count=len(temps),
                    b_restore_calls=attempts["restore/b.dat"])
    finally:
        # Only the exact synthetic filenames introduced by this case.
        for p in tracked:
            assert p.resolve().parent in (src, stage, back, archive)
            assert p.parent.resolve().parent == root and root.parent == HERE
            p.unlink(missing_ok=True)
        for directory in (src, stage, back, archive):
            if directory.exists():
                assert directory.resolve().parent == root
                directory.rmdir()
        root.rmdir()


def verify():
    code, line = helpers()
    rename_faults = [phase + "_" + operation for phase in ("before", "after")
                     for operation in ("out_old/b.dat", "install/b.dat", "install/c.dat")]
    cases = {case: exercise(code, line, case) for case in (
        "success", *rename_faults, "postcheck", "transient_missing", "persistent_missing",
        "persistent_present", "after_restore", "second_interrupt", "before_prior_record",
        "compensation_failed", "temp_flush", "archive")}
    assert cases["success"]["new"] and cases["success"]["raised"] == "success"
    for k in (*rename_faults, "postcheck", "transient_missing", "after_restore"):
        x = cases[k]
        assert x["old"] and x["checks"][-1] == "old-ok" and x["raised"] == "Interrupt", (k, x)
        assert not x["pending_count"] and not x["temp_count"]
    assert cases["transient_missing"]["b_restore_calls"] == 2
    for k in ("persistent_missing", "before_prior_record", "compensation_failed"):
        x = cases[k]
        assert x["missing"] == x["prior_pending"] == ["b.dat"] and not x["still_new"], (k, x)
        assert x["checks"][-1] == "old-failed"
    assert cases["persistent_missing"]["b_restore_calls"] == 3
    assert cases["before_prior_record"]["hits"] == ["before_prior_record"]
    assert cases["before_prior_record"]["b_restore_calls"] == 0
    assert cases["compensation_failed"]["b_restore_calls"] == 1
    assert cases["persistent_present"]["still_new"] == ["b.dat"]
    assert cases["second_interrupt"]["still_new"] == ["a.dat", "b.dat"]
    assert cases["temp_flush"]["old"] and cases["temp_flush"]["temp_count"] == 1
    assert cases["archive"]["new"] and cases["archive"]["raised"] == "PermissionError"
    return dict(source=PIN, synthetic_only=True, scenarios=len(cases), cases=cases)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
