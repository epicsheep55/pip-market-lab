"""Correct a synthetic identifier collision without modifying the original failed fixture."""
from __future__ import annotations
import asyncio
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import vaults as v
from lab import require


async def compare(**kw):
    failed = HERE/"Vaults-v5.json"
    require(v.b.pin(failed) == "e4617fdd7e94f1f62d32d7e32363c5c89634ab0fa909a48709d9a48661189038",
            "changed earlier result")
    old = json.loads(failed.read_bytes())
    require(v.b.pin(HERE/"vaults.py")==old["checker"] and v.b.pin(HERE/"bindings.py")==old["binding_code"],
            "unexpected fixture change")
    baseline = v.b.change
    def distinct(q, c, report, problem):
        baseline(q, c, report, problem)
        if problem=="only_foreign":
            report["markets"][0]["pubkey"] = v.s.opaque(190)
            require(report["markets"][0]["pubkey"] != c.pair, "test keys coincide")
    v.b.change = distinct
    try:
        result = await v.compare(**kw)
    finally:
        v.b.change = baseline
    require(result["cases"]["only_foreign"]["largest"] == 16., "wrong pool excluded")
    if not kw:
        changes = [k for k in old["cases"] if result["cases"][k] != old["cases"][k]]
        require(changes == ["only_foreign"], "other fixture results changed")
    result.update(revised=v.b.pin(Path(__file__)), failed=v.b.pin(failed),
                  note="Distinct foreign key. Prior fixture accidentally repeated the candidate key.")
    return result


if __name__ == "__main__":
    print(json.dumps(asyncio.run(compare()), sort_keys=True, indent=2))
