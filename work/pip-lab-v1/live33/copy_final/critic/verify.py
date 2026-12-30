"""PIP-470 copy correction. No installer import or process/clock access.

Only six pinned helper definitions are loaded. All changes target fresh
three-file synthetic folders created directly inside this proof directory.
"""
import ast
import hashlib
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / "operator" / "deploy_files2.py"
PIN = "cca56cc6bfcf21dd47233c2ace70365f7c4fb688901caae78f8244b61f9d50b4"
NAMES = ("a.dat", "b.dat", "c.dat")
OLD = {k: ("original-" + k).encode() for k in NAMES[:2]}
NEW = {k: ("revision-" + k).encode() for k in NAMES}


class Aborted(BaseException):
    pass


class SecondInterrupt(BaseException):
    pass


def extract():
    text = SOURCE.read_bytes()
    assert hashlib.sha256(text).hexdigest() == PIN
    wanted = {"check", "sha", "blob", "replace_file", "restore", "apply"}
    nodes = [n for n in ast.parse(text).body if type(n) is ast.FunctionDef and n.name in wanted]
    assert {n.name for n in nodes} == wanted and len(nodes) == len(wanted)
    return compile(ast.Module(body=nodes, type_ignores=[]), "synthetic-copy-helpers", "exec")


def hashes(tree):
    return {k: hashlib.sha256(v).hexdigest() for k, v in tree.items()}


def run(helpers, case):
    root = Path(tempfile.mkdtemp(prefix="copy-correction-", dir=HERE)).resolve()
    assert root.name.startswith("copy-correction-") and root.parent == HERE
    src, stage, back = (root / n for n in ("synthetic", "candidate", "retained"))
    for directory, data in ((src, OLD), (stage, NEW), (back, OLD)):
        directory.mkdir()
        assert directory.resolve().parent == root
        for k, content in data.items():
            with (directory / k).open("xb") as handle:
                handle.write(content)
    order, waits, checked = [], [], []

    def tree():
        return {k: (src / k).read_bytes() for k in NAMES if (src / k).is_file()}

    def validate(folder, expected):
        assert folder == src
        label = "old" if expected == hashes(OLD) else "new"
        matches = hashes(tree()) == expected
        checked.append([label, matches])
        if not matches:
            raise RuntimeError("incomplete restore")

    def publish(tmp, path):
        name = path.name
        assert name in NAMES and path.resolve().parent == src
        assert tmp.resolve().parent == src and tmp.name.startswith(name + ".changing-")
        restoring = tmp.read_bytes() == OLD.get(name)
        if restoring:
            order.append(name)
            if name == "b.dat":
                if case == "rollback_failure" or (case == "transient" and order.count(name) == 1):
                    raise OSError("simulated restore error")
                if case == "locked":
                    raise PermissionError("simulated persistent sharing conflict")
                if case == "second_interrupt":
                    raise SecondInterrupt()
        elif case == "before_" + name:
            raise Aborted()
        (os.replace if name in OLD else os.rename)(tmp, path)
        if not restoring and case == "after_" + name:
            raise Aborted()
        if restoring and name == "b.dat" and case == "after_restore":
            raise OSError("restore published before exception")

    def postcheck():
        if case in ("postcheck", "rollback_failure", "transient", "after_restore",
                    "locked", "second_interrupt"):
            raise Aborted()

    try:
        env = dict(SRC=src, STAGE=stage, BACK=back, FILES=NAMES, old=hashes(OLD),
                   new=hashes(NEW), verify=validate, Path=Path, tempfile=tempfile,
                   hashlib=hashlib, time=SimpleNamespace(sleep=waits.append),
                   os=SimpleNamespace(fsync=os.fsync, rename=publish, replace=publish))
        exec(helpers, env)
        outcome = "success"
        try:
            env["apply"](postcheck)
        except (Aborted, RuntimeError, SecondInterrupt) as exc:
            outcome = type(exc).__name__
        contents = tree()
        assert not list(src.glob("*.changing-*"))
        assert all((back / k).read_bytes() == v for k, v in OLD.items())
        changed = [k for k in NAMES if contents.get(k) != OLD.get(k)]
        assert all(contents[k] == NEW[k] for k in changed)
        return dict(outcome=outcome, residual_revisions=changed,
                    original_restored=contents == OLD, revision_complete=contents == NEW,
                    restore_order=order, checks=checked, retry_delays_simulated=len(waits))
    finally:
        # No recursive cleanup. Retain unexpected names for review.
        for directory in (src, stage, back):
            assert root.parent == HERE and directory.resolve().parent == root
            for k in NAMES:
                p = directory / k
                assert p.resolve().parent == directory
                p.unlink(missing_ok=True)
            directory.rmdir()
        root.rmdir()


def verify():
    helpers = extract()
    original = ("success", "before_b.dat", "after_b.dat", "before_c.dat", "after_c.dat",
                "postcheck", "rollback_failure")
    extra = ("transient", "after_restore", "locked", "second_interrupt")
    cases = {case: run(helpers, case) for case in original + extra}
    assert cases["success"]["revision_complete"] and cases["success"]["outcome"] == "success"
    for k in (*original[1:6], "transient", "after_restore"):
        assert cases[k]["original_restored"] and cases[k]["outcome"] == "Aborted", k
        assert cases[k]["checks"][-1] == ["old", True]
    assert cases["transient"]["restore_order"] == ["b.dat", "a.dat", "b.dat"]
    assert cases["after_restore"]["restore_order"] == ["b.dat", "a.dat"]
    for k, attempts in (("rollback_failure", 3), ("locked", 15)):
        assert cases[k]["outcome"] == "RuntimeError"
        assert cases[k]["residual_revisions"] == ["b.dat"]
        assert cases[k]["restore_order"].count("b.dat") == attempts
        assert cases[k]["restore_order"].count("a.dat") == 1
        assert cases[k]["checks"][-1] == ["old", False]
    second = cases["second_interrupt"]
    assert second["outcome"] == "SecondInterrupt" and second["restore_order"] == ["b.dat"]
    assert second["residual_revisions"] == ["a.dat", "b.dat"]
    return dict(source=PIN, synthetic_only=True, original_cases=len(original),
                additional_cases=len(extra), cases=cases, no_installer_invoked=True)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
