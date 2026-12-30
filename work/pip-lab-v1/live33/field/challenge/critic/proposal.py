"""Offline-only proposed change. Compile nine pinned helpers in memory.

Exercise the original STORE_SUBSCR interruption and challenge both automatic
recovery paths. No copy helper in the operator folder is edited or imported.
"""
import ast
import hashlib
import json
import os
from pathlib import Path
import runpy
import tempfile
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
HARNESS = HERE / "verify.py"
assert hashlib.sha256(HARNESS.read_bytes()).hexdigest() == (
    "72ee7f766f5d3387fb9ca5773f0f3b3c598581e8b43777903dbade2a2d06ebdb")
base = runpy.run_path(str(HARNESS))


def proposal():
    raw = base["SOURCE"].read_bytes()
    assert hashlib.sha256(raw).hexdigest() == base["PIN"]
    src = raw.decode("utf-8")
    edits = (
        ("def displace(p,identity,digest):", "def displace(p,identity,digest,prior_item=None):"),
        ("    try:\n        os.rename(p,tmp)",
         "    if prior_item is not None:prior_item['prior']=tmp\n"
         "    try:\n        os.rename(p,tmp)"),
        ("        if tmp.exists() and not p.exists():os.rename(tmp,p)",
         "        if tmp.exists() and not p.exists():\n"
         "            check(ident(tmp)==identity,'pending identity changed')\n"
         "            blob(tmp,digest)\n"
         "            os.rename(tmp,p)"),
        ("item['prior']=displace(p,item['original'],old[k])",
         "item['prior']=displace(p,item['original'],old[k],item)"),
    )
    for before, after in edits:
        assert src.count(before) == 1
        src = src.replace(before, after)
    names = {"check", "sha", "blob", "ident", "displace", "replace_file", "restore", "keep", "apply"}
    nodes = [n for n in ast.parse(src).body if type(n) is ast.FunctionDef and n.name in names]
    assert len(nodes) == len(names) and {n.name for n in nodes} == names
    line, = [i for i, t in enumerate(src.splitlines(), 1) if "item['prior']=displace(" in t]
    return compile(ast.Module(body=nodes, type_ignores=[]), "synthetic-early-record", "exec"), line


def refuse_foreign(code, during, mutation):
    root = Path(tempfile.mkdtemp(prefix="pending-test-", dir=HERE)).resolve()
    assert root.parent == HERE and root.name.startswith("pending-test-")
    k = "original.dat"
    target, own = root / k, root / "retained.dat"
    data, other = b"expected", b"modified"
    assert len(data) == len(other)
    tracked = {target, own}
    with target.open("xb") as f:
        f.write(data)
    item = {}
    foreign_identity = None

    def substitute(path):
        nonlocal foreign_identity
        assert path in tracked and path.parent == root and not target.exists()
        st = path.stat()
        if mutation == "identity":
            # Keep the real original under a distinct name so its ID cannot
            # be recycled. Match bytes, size and timestamp on the impostor.
            os.rename(path, own)
            with path.open("xb") as f:
                f.write(data)
        else:
            # Same inode, same length and original timestamp. Only the digest differs.
            with path.open("r+b") as f:
                assert path == item["prior"]
                f.write(other)
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
        foreign_identity = env["ident"](path)
        assert (foreign_identity == item["original"]) == (mutation == "digest")
        assert (path.read_bytes() == data) == (mutation == "identity")

    def rename(p, q):
        assert p in tracked and p.resolve().parent == root and q.resolve().parent == root
        assert not q.exists()
        tracked.add(q)
        if p == target:
            assert item["prior"] == q  # the pathname is already recorded
        os.rename(p, q)
        if during == "immediate" and p == target:
            substitute(q)
            raise base["Interrupt"]()

    try:
        digest = hashlib.sha256(data).hexdigest()
        env = dict(SRC=root, old={k: digest}, new={}, Path=Path, hashlib=hashlib,
                   os=SimpleNamespace(name=os.name, rename=rename, urandom=os.urandom))
        exec(code, env)
        item["original"] = env["ident"](target)
        try:
            prior = env["displace"](target, item["original"], digest, item)
            assert during == "rollback" and prior == item["prior"]
            substitute(prior)
            env["restore"](k, item)
        except RuntimeError as exc:
            reason = str(exc)
            if mutation == "identity":
                assert reason == ("pending identity changed" if during == "immediate"
                                  else "previous file change")
            else:
                assert reason.startswith("unexpected version ")
        else:
            raise AssertionError("foreign content reached the target")
        assert not target.exists() and foreign_identity is not None
        assert env["ident"](item["prior"]) == foreign_identity
        assert item["prior"].read_bytes() == (data if mutation == "identity" else other)
        if mutation == "identity":
            assert own.read_bytes() == data and env["ident"](own) == item["original"]
        return "blocked"
    finally:
        for path in tracked:
            assert path.resolve().parent == root and root.parent == HERE
            path.unlink(missing_ok=True)
        root.rmdir()


def corrected_probe():
    # Keep the same bytecode stop and synthetic fault. The original probe
    # asserted a missing log entry, which is precisely what the proposal fixes.
    text = HARNESS.read_text(encoding="utf-8")
    before = '"prior" not in frame.f_locals["item"]'
    after = 'frame.f_locals["item"]["prior"].is_file()'
    assert text.count(before) == 1
    fn, = [n for n in ast.parse(text.replace(before, after)).body
           if type(n) is ast.FunctionDef and n.name == "exercise"]
    namespace = dict(base)
    exec(compile(ast.Module(body=[fn], type_ignores=[]), "same-fault-logged-path", "exec"), namespace)
    return namespace["exercise"]


def verify():
    code, line = proposal()
    exercise = corrected_probe()
    corrected = {}
    for fault in ("before_prior_record", "compensation_failed", "after_out_old/b.dat"):
        case = exercise(code, line, fault)
        assert case["old"] and case["checks"][-1] == "old-ok"
        assert not case["pending_count"] and not case["temp_count"] and not case["missing"]
        if fault == "before_prior_record":
            assert case["hits"] == [fault] and case["b_restore_calls"] == 1
        if fault == "compensation_failed":
            assert case["b_restore_calls"] == 2
        corrected[fault] = "original bytes and identities restored"
    denied = {stage + "_" + mutation: refuse_foreign(code, stage, mutation)
              for stage in ("immediate", "rollback") for mutation in ("identity", "digest")}
    return dict(offline_proposal=True, original_source=base["PIN"],
                recovered=corrected, refused=denied, production_changes=0)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
