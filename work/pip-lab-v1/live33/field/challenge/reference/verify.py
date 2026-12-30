"""Replay the 13 synthetic owner conflicts against isolated revision 3 helpers.

Each pre-overwrite or pre-delete case now interrupts the first move of the
existing target to a pending name. No installer or module body is evaluated.
"""

import ast
import hashlib
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace


HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[2] / "operator" / "deploy_files3.py"
PIN = "0538462e4c81738595d9dad188557279cd3c42c2f44371649936f462428e0686"
PRIOR, INCOMING, DIFFERENT = b"prior synthetic version", b"incoming synthetic version", b"distinct outside edit"
CASES = (
    (True, "before_check", DIFFERENT),
    (True, "before_publish", DIFFERENT),
    (True, "after_publish", DIFFERENT),
    (True, "after_publish", INCOMING),
    (True, "after_publish", PRIOR),
    (True, "before_restore", DIFFERENT),
    (True, "before_restore", INCOMING),
    (False, "before_publish", DIFFERENT),
    (False, "after_publish", DIFFERENT),
    (False, "after_publish", INCOMING),
    (True, "before_publish", PRIOR),
    (False, "before_unlink", INCOMING),
    (False, "before_unlink", DIFFERENT),
)


def require(test, label):
    if not test:
        raise ValueError(label)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def primitives():
    require(os.name == "nt" and SOURCE.resolve() == SOURCE, "Windows source scope")
    data = SOURCE.read_bytes()
    require(digest(data) == PIN, "changed release revision")
    selected = {"check", "sha", "blob", "verify", "ident", "displace", "replace_file", "restore"}
    body = [node for node in ast.parse(data).body
            if isinstance(node, ast.FunctionDef) and node.name in selected]
    require(len(body) == len(selected), "isolated helpers")
    return compile(ast.Module(body=body, type_ignores=[]), "synthetic_primitives", "exec")


def trial(code, existing, point, payload):
    with tempfile.TemporaryDirectory(prefix="conflict-", dir=HERE) as folder:
        root = Path(folder).resolve()
        require(root.parent == HERE, "fixture scope")
        source = root / "candidate"
        source.mkdir()
        key = "synthetic.txt"
        target = source / key
        if existing:
            target.write_bytes(PRIOR)
        owner = root / "independent.txt"
        owner.write_bytes(payload)
        old = {key: digest(PRIOR)} if existing else {}
        new = {key: digest(INCOMING)}
        phase = "publish"
        hooks = []

        def inject():
            require(not hooks and owner.is_file(), "one outside write")
            if target.exists():
                require(ident(target)[:2] != owner_id[:2], "independent file required")
            hooks.append(point)
            os.replace(owner, target)

        def move(a, b):
            require(a.resolve().parent == b.resolve().parent == source, "move scope")
            moving_existing = a == target and b.name.startswith(key + ".pending-")
            publishing = a.name.startswith(key + ".new-") and b == target
            restoring = a.name.startswith(key + ".pending-") and b == target
            require(moving_existing or publishing or restoring, "unexpected operation")
            if not hooks:
                if phase == "publish" and point == "before_publish" and (
                        moving_existing if existing else publishing):
                    inject()
                if phase == "rollback" and moving_existing and point in ("before_restore", "before_unlink"):
                    inject()
                second = (phase == "publish" and publishing) or (phase == "rollback" and restoring)
                if second and point == "vacant_" + phase:
                    require(existing and not target.exists(), "target must be vacant")
                    inject()
            os.rename(a, b)
            if phase == "publish" and publishing and point == "after_publish":
                inject()

        env = dict(Path=Path, hashlib=hashlib, tempfile=tempfile, SRC=source, STAGE=root / "unused",
                   FILES=(key,), old=old, new=new, os=SimpleNamespace(
                       name=os.name, fsync=os.fsync, urandom=os.urandom, rename=move))
        exec(code, env)
        ident = env["ident"]
        owner_id = ident(owner)
        item = {"original": ident(target) if existing else None}

        def accepted(action, *args):
            try:
                env[action](*args)
            except (RuntimeError, FileExistsError):
                return False
            return True

        if point == "before_check":
            inject()
        published = accepted("replace_file", target, INCOMING, {key: item})
        new_ok = accepted("verify", source, new)
        phase = "rollback"
        restored = any(accepted("restore", key, item) for _ in range(3))
        old_ok = accepted("verify", source, old)
        require(hooks == [point] and not owner.exists(), "conflict hook missed")
        retained = target.exists() and ident(target) == owner_id and target.read_bytes() == payload
        if point.startswith("vacant_"):
            prior = item["prior"]
            require(ident(prior) == item["original"] and prior.read_bytes() == PRIOR, "prior retained")
            incoming = item["temp" if point == "vacant_publish" else "rolled_back"]
            require(ident(incoming) == item["new"] and incoming.read_bytes() == INCOMING, "incoming retained")
        return dict(existing=existing, timing=point,
                    owner_content={PRIOR: "prior", INCOMING: "incoming", DIFFERENT: "different"}[payload],
                    publish_returned=published, new_manifest=new_ok, restore_returned=restored,
                    rollback_manifest=old_ok, owner_retained=retained)


def verify():
    code = primitives()
    rows = [trial(code, *case) for case in CASES]
    require(all(row["owner_retained"] and not row["restore_returned"] for row in rows),
            "outside file overwritten or falsely restored")
    require([i for i, row in enumerate(rows) if row["publish_returned"]] == [5, 6, 11, 12],
            "unexpected publication result")
    require([i for i, row in enumerate(rows) if row["rollback_manifest"]] == [4, 10],
            "equal-prior content cases")
    require([i for i, row in enumerate(rows) if row["new_manifest"]] == [3, 5, 6, 9, 11, 12],
            "equal-incoming content cases")
    return dict(status="PASS owner preservation", source_sha256=PIN,
                synthetic_cases=rows, owner_retained=sum(r["owner_retained"] for r in rows),
                owner_losses=0, equal_prior_manifest_despite_refused_restore=2,
                installer_calls=0, restarts=0)


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
