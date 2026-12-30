"""Static release membership and isolated copy primitives on synthetic files.

No deployment module imports, installer, application, process or state access.
The hook simulates a distinct writer immediately around a filesystem action.
Returning a reproduced conflict is a release hold, not a successful release.
"""

import ast
import hashlib
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace


HERE = Path(__file__).resolve().parent
OP = HERE.parents[1] / "operator"
PINS = {
    "deploy_files2.py": "cca56cc6bfcf21dd47233c2ace70365f7c4fb688901caae78f8244b61f9d50b4",
    "switch2.py": "f2b454f83f53153c6eea85b725b238519a6ac0f08e5149a41f6f91e77e355529",
    "deploy_files.py": "7ea5c23965065182e645753e47348cfa0fea8106eb51bfc5775655159c26a36d",
    "Baseline.json": "0fb7893892e0d3537234b1f094945bd8233d3eeb32f0d369352fa7c7b8c56fae",
    "trial02.json": "b730ee2beff8ba2f4b5ef48ea1a803f35bfad87aac26382e8862853cbb57bed0",
}
BEFORE, AFTER, OTHER = b"prior synthetic version", b"incoming synthetic version", b"distinct outside edit"


def require(value, label):
    if not value:
        raise ValueError(f"Copy evidence mismatch: {label}")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def source(name):
    path = OP / name
    require(path.resolve() == path and path.is_file(), name)
    data = path.read_bytes()
    require(digest(data) == PINS[name], name)
    return data


def selection(tree):
    return {n.targets[0].id: ast.dump(n.value) for n in tree.body if isinstance(n, ast.Assign)
            and isinstance(n.targets[0], ast.Name) and n.targets[0].id in
            ("FILES", "STAGE", "old", "new", "manifest", "BACK", "SRC")}


def scope():
    copy = ast.parse(source("deploy_files2.py"))
    prior = ast.parse(source("deploy_files.py"))
    switch = ast.parse(source("switch2.py"))
    require(selection(copy) == selection(prior) and len(selection(copy)) == 7, "version or target mismatch")
    before, after = (json.loads(source(name)) for name in ("Baseline.json", "trial02.json"))
    files, = (ast.literal_eval(n.value) for n in copy.body if isinstance(n, ast.Assign)
              and isinstance(n.targets[0], ast.Name) and n.targets[0].id == "FILES")
    changes = {p for p in after if before.get(p) != after[p]}
    require(len(files) == 14 and changes == set(files) and before.keys() <= after.keys()
            and (len(before), len(after)) == (330, 337), "manifest authority")
    require(any(isinstance(n, ast.ImportFrom) and n.module == "deploy_files2" for n in switch.body), "copy version")
    install, = (n for n in switch.body if isinstance(n, ast.FunctionDef) and n.name == "install")
    launch, = (n for n in ast.walk(install) if isinstance(n, ast.Call) and ast.unparse(n) == "launch(gap_id, fault is None)")
    handler, = (n for n in ast.walk(install) if isinstance(n, ast.ExceptHandler))
    require(ast.unparse(handler.body[0]) == "verify(SRC, old)" and handler.lineno < launch.lineno,
            "restoration check order")
    checks = [n.lineno for n in ast.walk(install) if isinstance(n, ast.Call) and ast.unparse(n) == "verify(SRC, new)"]
    require(len(checks) == 1 and checks[0] > launch.lineno, "success check order")
    # Isolate only the raw file helpers. Never evaluate the original module body.
    names = {"check", "sha", "blob", "replace_file", "restore", "verify"}
    functions = [n for n in copy.body if isinstance(n, ast.FunctionDef) and n.name in names]
    require(len(functions) == len(names), "primitive selection")
    return compile(ast.Module(body=functions, type_ignores=[]), "synthetic_file_primitives", "exec")


def identity(path):
    stat = path.stat()
    return stat.st_dev, stat.st_ino


def trial(code, preexisting, point, payload):
    with tempfile.TemporaryDirectory(prefix="owner-", dir=HERE) as name:
        root = Path(name).resolve()
        require(root.parent == HERE, "temporary directory scope")
        src, backup = root / "candidate", root / "archive"
        src.mkdir()
        backup.mkdir()
        key = "synthetic.txt"
        target = src / key
        if preexisting:
            target.write_bytes(BEFORE)
            (backup / key).write_bytes(BEFORE)
        foreign = root / "independent.txt"
        foreign.write_bytes(payload)
        owner_id = identity(foreign)
        old = {key: digest(BEFORE)} if preexisting else {}
        new = {key: digest(AFTER)}
        attempts = {}
        phase = "publish"

        def inject():
            require(foreign.exists() and foreign.parent == root and target.parent == src, "owner fixture")
            if target.exists():
                require(identity(target) != owner_id, "same object")
            os.replace(foreign, target)

        def move(tmp, dest):
            require(dest == target and tmp.resolve().parent == src, "fixture boundary")
            if point == "before_" + phase:
                inject()
            if preexisting:
                os.replace(tmp, dest)
            else:
                # Windows rename refuses an existing target. Emulate that
                # rule on other systems only for this synthetic fixture.
                if os.name != "nt" and dest.exists():
                    raise FileExistsError("target exists")
                os.rename(tmp, dest)
            if point == "after_" + phase:
                inject()

        def no_wait(_):
            raise ValueError("unexpected filesystem delay")

        env = dict(Path=Path, tempfile=tempfile, hashlib=hashlib, old=old, new=new, FILES=(key,),
                   SRC=src, BACK=backup, STAGE=root / "unused", time=SimpleNamespace(sleep=no_wait),
                   os=SimpleNamespace(fsync=os.fsync, replace=move, rename=move))
        exec(code, env)

        def accepts(action, *args):
            try:
                env[action](*args)
            except (RuntimeError, FileExistsError):
                return False
            return True

        if point == "before_check":
            inject()
        published = accepts("replace_file", target, AFTER, attempts)
        require(key in attempts, "attempted-file registration")
        new_ok = accepts("verify", src, new)
        # Model a later failure requiring reversal of this one attempted file.
        phase = "restore"
        restored = accepts("restore", key, attempts[key])
        old_ok = accepts("verify", src, old)
        require(not foreign.exists(), "timing hook did not run")
        retained = target.exists() and identity(target) == owner_id and target.read_bytes() == payload
        return dict(existing=preexisting, timing=point, owner_content={BEFORE: "prior", AFTER: "incoming",
                    OTHER: "different"}[payload], publish_returned=published, new_manifest=new_ok,
                    restore_returned=restored, rollback_manifest=old_ok, owner_retained=retained)


def verify():
    code = scope()
    cases = [(True, "before_check", OTHER), (True, "before_publish", OTHER),
             (True, "after_publish", OTHER), (True, "after_publish", AFTER),
             (True, "after_publish", BEFORE), (True, "before_restore", OTHER),
             (True, "before_restore", AFTER), (False, "before_publish", OTHER),
             (False, "after_publish", OTHER), (False, "after_publish", AFTER)]
    rows = [trial(code, *args) for args in cases]
    losses = [i for i, row in enumerate(rows) if not row["owner_retained"]]
    require(losses == [1, 5, 6], "owner-loss witnesses")
    require(all(rows[i]["rollback_manifest"] for i in losses), "rollback blind spot")
    require(all(rows[i]["new_manifest"] and not rows[i]["rollback_manifest"] for i in (3, 9)),
            "equal bytes, distinct file identity")
    require(all(not rows[i]["rollback_manifest"] for i in (0, 2, 7, 8)), "different content gate")
    return dict(status="HOLD", changed_paths=14, manifest_authority_unchanged=True,
                rollback_requires_old_manifest=True, last_new_manifest_check_after_launch=True,
                synthetic_cases=rows, owner_losses=len(losses), installer_calls=0, restarts=0)


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
