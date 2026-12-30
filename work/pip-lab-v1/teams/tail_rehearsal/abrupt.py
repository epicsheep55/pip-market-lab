"""Separate test of an abrupt exit by an isolated, self-created synthetic writer."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from controls import HERE, check, sha, verify
from gate import gate
from model import bundle, encoded, marker

SEED = marker(1)
PROOF = encoded(bundle(2))
ADD = b"\n"+marker(2)+b"\n"
STAGES = dict(before=0, after_lf=1, fragment=18, object=len(ADD)-1,
              unbuffered=len(ADD), synchronized=len(ADD))
PLAN = "158b30f2837596ac088c3e353dbe667c1b6316d925e53fec38a63d68fb6c2f9f"
BASE = "8f2960f1bf3a176fcae27ed9407105ce2adb89216e755e31ce67c95c208ec922"


def controlled(root):
    check(root.resolve() == root and root.parent == HERE and
          re.fullmatch(r"abrupt-[a-z0-9_]{8}", root.name))
    paths = [root/k for k in ("seed.dat", "example.dat", "witness.dat")]
    check(all(f.resolve() == f and f.is_file() and f.stat().st_nlink == 1 for f in paths))
    check(paths[0].read_bytes() == SEED and paths[2].read_bytes() == PROOF)
    return paths[1]


def child(stage):
    check(stage in STAGES)
    target = controlled(Path.cwd())
    check(target.read_bytes() == SEED and gate(2, PROOF, SEED) == ADD)
    amount = STAGES[stage]
    if amount:
        # No with-block, implicit Python flush, explicit close or graceful termination.
        fd = target.open("ab", buffering=0)
        check(fd.write(ADD[:amount]) == amount)
        if stage == "synchronized":
            os.fsync(fd.fileno())
    os._exit(73)  # Only this throwaway process exits.


def run_one(stage):
    with TemporaryDirectory(prefix="abrupt-", dir=HERE) as folder:
        root = Path(folder)
        for name, data in (("seed.dat", SEED), ("example.dat", SEED), ("witness.dat", PROOF)):
            with (root/name).open("xb") as f:
                check(f.write(data) == len(data))
        controlled(root)
        proc = subprocess.run([sys.executable, "-I", "-B", "-S", str(HERE/"abrupt.py"), "child", stage],
                              cwd=root, stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
        check(proc.returncode == 73 and not proc.stdout and not proc.stderr, "child did not reach exit point")
        target = controlled(root)
        retained = target.read_bytes()
        check(retained == SEED+ADD[:STAGES[stage]], "unexpected retained prefix")
        suffix = gate(2, PROOF, retained)
        if stage == "fragment":
            check(suffix is None and target.read_bytes() == retained)
            check(gate(2, PROOF, target.read_bytes()) is None)
        else:
            check(suffix is not None and retained+suffix == SEED+ADD)
            if suffix:
                with target.open("ab") as f:
                    check(f.write(suffix) == len(suffix))
                    f.flush()
                    os.fsync(f.fileno())
            else:
                with target.open("r+b") as f:
                    os.fsync(f.fileno())
            for _ in range(2):
                data = controlled(root).read_bytes()
                check(data == SEED+ADD and gate(2, PROOF, data) == b"")
        after = controlled(root).read_bytes()
        check(after.startswith(retained))
        return dict(exit_code=proc.returncode, retained=sha(retained), final=sha(after),
                    appended=len(after)-len(retained), pending=suffix is None)


def main():
    verify()
    check(sha((HERE/"ProcessPlan.md").read_bytes()) == PLAN)
    check(sha((HERE/"Results.json").read_bytes()) == BASE)
    if len(sys.argv) == 3 and sys.argv[1] == "child":
        child(sys.argv[2])
    check(sys.argv[1:] in ([], ["--save"]))
    results = {name: run_one(name) for name in STAGES}
    proof = dict(plan=PLAN, prior=BASE, source=sha(Path(__file__).read_bytes()),
                 seed=sha(SEED), witness=sha(PROOF), stages=results)
    data = (json.dumps(proof, sort_keys=True, indent=2)+"\n").encode("ascii")
    out = HERE/"Process.json"
    check(out.resolve() == out)
    if sys.argv[1:] and not out.exists():
        with out.open("xb") as f:
            f.write(data)
    check(out.read_bytes() == data)
    print(out.name, sha(data), len(results), "abrupt exits,", sum(d["pending"] for d in results.values()), "held")


if __name__ == "__main__":
    main()
