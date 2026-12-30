"""Run a preserved binding challenge against a separately pinned source copy in the lab."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bindings
import vaults2
from lab import require


PINS = {"ballot":("Bindings-v5.json","315f2f620f3043ccd765f6a5dafa984f9828c6b49e2becaf07e1109c81f10b7a"),
        "vault":("Vaults-v5-revised.json","79e7d92b2df2c91f166198251aea0439289a3ae69983f5319aed7b020b38f8f2")}


async def run(kind, folder, feed_pin):
    require(kind in PINS and re.fullmatch(r"[0-9a-f]{64}",feed_pin), "expected a study and SHA-256")
    require(re.fullmatch(r"(?:[a-zA-Z][a-zA-Z0-9_-]*/){1,6}scratch",folder), "invalid lab copy")
    base = HERE.parents[1] / folder
    require(base.resolve() == base and base.is_relative_to(HERE.parents[1]), "not a local lab copy")
    name, expected = PINS[kind]
    require(bindings.pin(HERE/name) == expected, "reference receipt changed")
    initial = json.loads((HERE/name).read_bytes())
    require(bindings.pin(HERE/"bindings.py") ==
            (initial["checker"] if kind=="ballot" else initial["binding_code"]), "challenge changed")
    if kind == "vault":
        require(bindings.pin(HERE/"vaults2.py") == initial["revised"], "vault challenge changed")
    procedure = bindings.compare if kind == "ballot" else vaults2.compare
    result = await procedure(candidate=base, feed_pin=feed_pin)
    old, current = initial["cases"], result["cases"]
    require(set(old) == set(current), "case list changed")
    delta = [k for k in sorted(old) if old[k] != current[k]]
    issues = "surviving_conflicts" if kind=="ballot" else "unsupported_exclusions"
    return dict(study=kind, source=folder, version5=expected, wrapper=bindings.pin(Path(__file__)),
                changed=delta, changes_outside_conflicts=sorted(set(delta)-set(initial[issues])),
                unresolved=sorted(result[issues]), raw=result)


if __name__ == "__main__":
    require(len(sys.argv)==4, "study, lab-relative scratch folder and approved feeds.py SHA-256 required")
    print(json.dumps(asyncio.run(run(*sys.argv[1:])), sort_keys=True, indent=2))
