"""Read-only. Python 3.12 -B -I -S. The staged code is only read as text."""
import ast
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
PINS = {
    "../../operator/trial03/live/watch.py":"571f91593a89279cd3f601a83a85d1792fe28c1b296d2880ef0ae5966e33e172",
    "../../operator/trial03/core/pipeline.py":"ee62dfeae4c93f650512806f03a84eaa80d248c1022911dfbbbada5528c55090",
    "../eight/Study.json":"453df44ec5a579859463daea19cbe0c5f34ce1a1a265fb0b1a7075ddd29e8f59",
    "../protocol/Protocol.md":"281ac7f9d9c6f324f4a55b1232d7e61abae8be82e54e243eca23ed114fd8990e",
    "controls/check.py":"ba80ddb05c01590217b1a18807e5d96ab441c669505b604e113097b4ee5a6773",
    "critic/check.py":"f662ca7b1e4c5cee6085291ecaeab7b6b34d83c6af2390a969bae13a6f880498",
    "handoff.py":"762379570ceb8e78127852f73afe24e520049049486c7c652d639904fbc8284f",
    "Owners.json":"3f1ac8d5783d3398c0c749e8c559d015ea1c3609bfa734d344ab2eb5009b4489"
}


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",",":"), allow_nan=False).encode("ascii")


def calculate():
    for path, pin in PINS.items():
        if sha256((HERE / path).read_bytes()).hexdigest() != pin:
            raise ValueError(path)
    study = json.loads((HERE / "../eight/Study.json").read_bytes())
    if (study["state"] != "unregistered" or study["collection_authorized"] is not False
            or study["opening"]["allow_reference_data"] is not False):
        raise ValueError("prior scope")
    owners = json.loads((HERE/"Owners.json").read_bytes())
    result = {}
    for owner in owners:
        module = runpy.run_path(str(HERE / owner["file"]))
        result[owner["id"]] = module["proof"]()
        if owner["id"] == "controls":
            sources = module["SOURCES"]
    if {k:v["checks"] for k,v in result.items()} != {"controls":59, "critic":7, "evidence50":35}:
        raise ValueError("test totals")
    staged = HERE.parents[1] / "operator/trial03"
    for path, terms in (
            ("core/limits.py", ("BUDGET = Decimal('10.00')",)),
            ("live/watch.py", ("if not view['armed'] or view['equity'] is None or view['cash'] is None:",
                               "view.update(equity=float(BUDGET), cash=float(BUDGET), reference_only=True)")),
            ("core/pipeline.py", ("plan = make_plan(token, book)", "options = reference_options(book, token, plan.amount,",
                                  "return await check(**options)", "return await check()"))):
        staged_text = ast.unparse(ast.parse((staged/path).read_bytes()))
        if any(term not in staged_text for term in terms):
            raise ValueError("review staged screening path")
    release = ast.unparse(ast.parse((HERE.parents[1]/"operator/study/release.py").read_bytes()))
    for term in ("EIGHT = dict(REFERENCE, cash=7.4, equity=8.0, capital=8.0",
                 "plan = make_plan(token, REFERENCE)", "await item.run()",
                 "target_8=amount(make_plan(token, EIGHT))"):
        if release.count(term) != 1:
            raise ValueError("review release profile and sequence")
    if not release.index("plan = make_plan(token, REFERENCE)") < release.index("await item.run()") < release.index("target_8=amount(make_plan(token, EIGHT))"):
        raise ValueError("diagnostic order")
    return dict(scope="Offline source checks and invented handoffs only", pins=PINS,
                fixed_sources=sources, proofs=result,
                availability={"400000":dict(reference_amount_allowed=False,native_path=False),
                              "600000":dict(reference_amount_allowed=True,native_path=False)},
                actual=dict(native_assignments=0, independently_verified_pairs=0, availability_ratio=None,
                            evidence_credit=0, verified_trades=0, market=study["prior_market"],
                            sales=study["prior_fresh_sales"],collection_authorized=False,live_authority=False))


if __name__ == "__main__":
    expected = canonical(calculate())
    if (HERE / "Result.json").read_bytes() != expected:
        raise ValueError("independent evidence changed")
    print("PASS",sha256(expected).hexdigest(),"No native assignments. No credit.")
