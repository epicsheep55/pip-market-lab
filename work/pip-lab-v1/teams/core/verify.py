"""Single read-only verification command for all deliverables in this folder."""
from pathlib import Path
import subprocess
import sys


STEPS = (
    ("data/test_hourly.py",),
    ("checks/capacity.py", "--check"),
    ("test_policy.py",),
    ("stress.py", "--check"),
    ("experiment.py", "--check"),
    ("fragility.py", "--check"),
    ("review/check.py",),
)


def main():
    root = Path(__file__).resolve().parent
    for name, *args in STEPS:
        step = subprocess.run([sys.executable, "-B", str(root / name), *args], cwd=root,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if step.returncode:
            sys.stdout.buffer.write(step.stdout)
            raise SystemExit(step.returncode)
        print("PASS", name, flush=True)
    print("Verified all seven checks including exact recomputation and independent audit.")


if __name__ == "__main__":
    main()

