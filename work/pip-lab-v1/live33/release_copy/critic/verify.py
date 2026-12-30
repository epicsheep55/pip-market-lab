"""Copy-only failure witnesses. No installer, switch, service, or operator module runs.

The frozen text contains just five helper definitions extracted before any fix.
Each test owns an exclusive synthetic child folder with three tiny placeholders.
"""
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace
import tempfile

HERE = Path(__file__).resolve().parent
SOURCE = "7ea5c23965065182e645753e47348cfa0fea8106eb51bfc5775655159c26a36d"
SWITCH = "0e5b6b37befab825568ea6ab028a6d6dc9b9d05838a2342c8a6afb6e65e0d023"
PIN = "4a3f94994bff6e4ea6e2eb46f73b349c4a0a4cf8397c7d5b9d302a5ef0940f49"
FILES = ("a.dat", "b.dat", "c.dat")
OLD = {k: ("original-" + k).encode() for k in FILES[:2]}
NEW = {k: ("revision-" + k).encode() for k in FILES}


class Interruption(BaseException):
    """An interrupt can occur immediately after filesystem publication."""


def hashes(items):
    return {k: hashlib.sha256(v).hexdigest() for k, v in items.items()}


def one(hook):
    folder = Path(tempfile.mkdtemp(prefix="copy-test-", dir=HERE)).resolve()
    assert folder.parent == HERE and folder.name.startswith("copy-test-")
    src, stage, back = (folder / name for name in ("source", "revision", "backup"))
    for place, items in ((src, OLD), (stage, NEW), (back, OLD)):
        place.mkdir()
        assert place.resolve().parent == folder
        for k, data in items.items():
            with (place / k).open("xb") as f:
                f.write(data)
    original, revision = hashes(OLD), hashes(NEW)
    failed = []

    def observed():
        return {k: (src / k).read_bytes() for k in FILES if (src / k).is_file()}

    def match(root, expected):
        assert root == src
        if hashes(observed()) != expected:
            raise RuntimeError("source does not match complete revision")

    def publish(tmp, target):
        assert target.resolve().parent == src and target.name in FILES
        assert tmp.resolve().parent == src and tmp.name.startswith(target.name + ".changing-")
        key = target.name
        restoring = tmp.read_bytes() == OLD.get(key)
        if restoring and key == "b.dat" and hook == "rollback_failure":
            failed.append(hook)
            raise OSError("simulated restore failure")
        if not restoring and hook == "before_" + key:
            failed.append(hook)
            raise Interruption()
        (os.replace if key in OLD else os.rename)(tmp, target)
        if not restoring and hook == "after_" + key:
            failed.append(hook)
            raise Interruption()

    def postcheck():
        if hook in ("postcheck", "rollback_failure"):
            failed.append("postcheck")
            raise Interruption()

    try:
        extracted = (HERE / "copy-only.txt").read_bytes()
        assert hashlib.sha256(extracted).hexdigest() == PIN
        shim = SimpleNamespace(fsync=os.fsync, rename=publish, replace=publish)
        ns = dict(SRC=src, STAGE=stage, BACK=back, FILES=FILES, old=original, new=revision,
                  os=shim, hashlib=hashlib, Path=Path, tempfile=tempfile, verify=match)
        exec(compile(extracted, "synthetic-copy-only", "exec"), ns)
        outcome = "success"
        try:
            ns["apply"](postcheck)
        except (Interruption, RuntimeError, OSError) as exc:
            outcome = type(exc).__name__
        contents = observed()
        changes = [k for k in FILES if contents.get(k) != OLD.get(k)]
        assert all(contents[k] == NEW[k] for k in changes)
        assert all((back / k).read_bytes() == data for k, data in OLD.items())
        assert not list(src.glob("*.changing-*"))
        return dict(faults=failed, raised=outcome, residual_revisions=changes,
                    old_matches=contents == OLD, new_matches=contents == NEW)
    finally:
        # Only the three exact synthetic names may be removed. Leave anything
        # else for review. No directory traversal or recursive deletion.
        for place in (src, stage, back):
            assert place.resolve().parent == folder and folder.parent == HERE
            for k in FILES:
                item = place / k
                assert item.resolve().parent == place
                item.unlink(missing_ok=True)
            place.rmdir()
        folder.rmdir()


def verify():
    cases = {name: one(name) for name in ("success", "before_b.dat", "after_b.dat",
                                         "before_c.dat", "after_c.dat", "postcheck",
                                         "rollback_failure")}
    assert cases["success"]["new_matches"] and cases["success"]["raised"] == "success"
    for name in ("before_b.dat", "before_c.dat", "postcheck"):
        assert cases[name]["old_matches"] and cases[name]["faults"] == [name]
    for k in ("b.dat", "c.dat"):
        r = cases["after_" + k]
        assert r["residual_revisions"] == [k] and r["raised"] == "RuntimeError"
    assert cases["rollback_failure"]["residual_revisions"] == ["a.dat", "b.dat"]
    assert cases["rollback_failure"]["faults"] == ["postcheck", "rollback_failure"]
    return dict(source=SOURCE, switch_inspected_only=SWITCH, synthetic=True, cases=cases,
                mixed_cases=sum(not (x["old_matches"] or x["new_matches"]) for x in cases.values()),
                switch_consequence="The original-version check would fail before restart on any mixed case.")


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
