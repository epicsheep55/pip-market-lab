"""PIP-419. Use the pinned PIP-395 audit unchanged with local study paths."""
import argparse
import hashlib
import json
import runpy
from decimal import localcontext
from pathlib import Path
from types import FunctionType


OUT = Path(__file__).resolve().parent
ROOT = OUT.parent
PRIOR = OUT.parents[1] / "round49/expansion"
BASE = PRIOR / "concentration.py"
SCHEMAS = ("Coins.csv", "Layers.csv", "Causes.csv", "Busy.csv", "Eligibility.csv", "R47Coins.csv", "R47.csv")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


if digest(BASE) != "3c225568b9b40c53ed303eb6b3982306fbe220d9f6d81abcd7714c904d86f640":
    raise ValueError("prior audit changed")
base = runpy.run_path(str(BASE))
concentration, tally, compare_rows = (base[k] for k in ("concentration", "tally", "compare_rows"))
LAYERS, NAMES, require = (base[k] for k in ("LAYERS", "NAMES", "require"))


def bind(changes):
    # Give the verified functions a private copy of their globals. The original
    # reference, code, output locations, and all prior records are untouched.
    context = dict(base, OUT=OUT, NEW=ROOT, DIAGNOSTICS=changes)
    for name in ("prior_comparison", "run"):
        context[name] = FunctionType(base[name].__code__, context, name)
    require(context["OUT"] != PRIOR and context["NEW"] == OUT.parent, "local output required")
    return context["run"]


def run(agreement, choices, changes):
    require(digest(ROOT/"Agreement.json") == agreement, "agreement")
    require(json.loads((ROOT/"Agreement.json").read_bytes())["schedule"] == choices, "released choices")
    require(digest(OUT/"Changes.csv") == changes, "preflight nomination comparison")
    require(digest(OUT/"eligibility.py") == "caff5a5ea29a6a38f90bb298a4798c22a62d607b81bf3be9ccb99fe484523d14",
            "eligibility checker changed")
    require(all(not (OUT/name).exists() for name in SCHEMAS), "retain earlier reports")
    with localcontext() as ctx:
        ctx.prec = 80
        bind(changes)(agreement, choices)
        runpy.run_path(str(OUT/"eligibility.py"), run_name="__main__")
    for name in SCHEMAS:
        with (OUT/name).open("rb") as actual, (PRIOR/name).open("rb") as expected:
            require(actual.readline() == expected.readline(), "column change " + name)
        print("schema verified", name, digest(OUT/name))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agreement", required=True)
    parser.add_argument("--choices", required=True)
    parser.add_argument("--changes", required=True)
    options = parser.parse_args()
    run(options.agreement, options.choices, options.changes)
