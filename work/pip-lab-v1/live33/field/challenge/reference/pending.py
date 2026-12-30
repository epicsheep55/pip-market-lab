"""Two isolated in-place edits after displacement and before validation."""

import hashlib
import json
import os
from pathlib import Path
import runpy
import tempfile
from types import SimpleNamespace


def trial(fixture, code, same_metadata):
    require = fixture["require"]
    prior = fixture["PRIOR"]
    payload = prior[:-1] + b"!" if same_metadata else prior + b"!"
    require(payload != prior, "distinct owner bytes")
    with tempfile.TemporaryDirectory(prefix="pending-", dir=fixture["HERE"]) as folder:
        root = Path(folder).resolve()
        require(root.parent == fixture["HERE"], "fixture scope")
        key = "synthetic.txt"
        target = root / key
        target.write_bytes(prior)
        # Separate the baseline from the ordinary write even on coarse clocks.
        os.utime(target, ns=(1700000000000000000, 1700000000000000000))
        old = {key: fixture["digest"](prior)}
        new = {key: fixture["digest"](fixture["INCOMING"])}
        moves = []

        def rename(a, b):
            require(a.resolve().parent == b.resolve().parent == root, "rename scope")
            if not moves:
                require(a == target and b.name.startswith(key + ".pending-"), "displacement")
                os.rename(a, b)
                require(not a.exists() and ident(b) == initial, "rename must precede edit")
                moves.append(b)
                times = b.stat()
                with b.open("r+b") as stream:
                    stream.seek(len(prior) - int(same_metadata))
                    stream.write(b"!")
                    stream.flush()
                    os.fsync(stream.fileno())
                if same_metadata:
                    os.utime(b, ns=(times.st_atime_ns, times.st_mtime_ns))
                require(ident(b)[:2] == initial[:2] and b.read_bytes() == payload, "in-place edit")
                require((ident(b) == initial) == same_metadata, "metadata control")
            else:
                require(len(moves) == 1 and a == moves[0] and b == target and not b.exists(),
                        "return to vacant source")
                os.rename(a, b)
                moves.append(b)

        env = dict(Path=Path, hashlib=hashlib, SRC=root, STAGE=root / "unused", old=old, new=new,
                   os=SimpleNamespace(name=os.name, urandom=os.urandom, rename=rename))
        exec(code, env)
        ident = env["ident"]
        initial = ident(target)

        def refused(action, *args):
            try:
                env[action](*args)
            except RuntimeError as exc:
                return str(exc)
            raise ValueError("expected refusal of " + action)

        error = refused("displace", target, initial, old[key])
        require(len(moves) == 2 and not moves[0].exists(), "source returned")
        expected = "unexpected version " + moves[0].name if same_metadata else "displaced file changed"
        require(error == expected, "unexpected detector")
        for _ in range(3):
            failure = refused("restore", key, {"original": initial})
            require(failure == ("unexpected version " + key if same_metadata else "source identity changed"),
                    "owner protection during restore")
        require(refused("verify", root, old) == "unexpected version " + key, "fallback check")
        require(ident(target)[:2] == initial[:2] and target.read_bytes() == payload, "edit survived")
        return dict(detector="digest" if same_metadata else "metadata", same_identity=True,
                    same_size=initial[3] == ident(target)[3], same_mtime=initial[2] == ident(target)[2],
                    refused_restores=3, owner_edit_retained=True, old_manifest_accepted=False)


def verify():
    helper = Path(__file__).resolve().with_name("verify.py")
    expected = "f9982b50acd941bb41f965ca8f55e2992b7ac2920cfea0cc79719628694ec776"
    if helper.resolve() != helper or hashlib.sha256(helper.read_bytes()).hexdigest() != expected:
        raise ValueError("unexpected helper revision")
    fixture = runpy.run_path(str(helper))
    code = fixture["primitives"]()
    rows = [trial(fixture, code, flag) for flag in (False, True)]
    return dict(status="PASS in-place preservation", source_sha256=fixture["PIN"],
                pending_cases=rows, owner_retained=len(rows), installer_calls=0, restarts=0)


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
