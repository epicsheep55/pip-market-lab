"""Independent observation of the real parser inside the closed, synthetic assay."""
from collections import Counter
from copy import deepcopy
from decimal import localcontext, ROUND_FLOOR
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent


def need(valid, message):
    if not valid:
        raise AssertionError(message)


def load(name):
    return run_path(str(HERE / name))


def guard_calls():
    state = dict(evaluating=False, denied=0)
    def audit(event, args):
        if (event.startswith(("socket.", "subprocess.")) or event == "os.system"
                or state["evaluating"] and event in ("open", "os.listdir", "os.scandir")):
            state["denied"] += 1
            raise PermissionError("offline fixture boundary")
    sys.addaudithook(audit)
    return state


def first():
    """Reproduce the prior decimal-context defect from untouched source."""
    old = HERE / "first"
    need(sha256((old / "adapter.py").read_bytes()).hexdigest() ==
         "9fbfb0fdb07d6266887a666ea7d388a1a8f59e788df65a5419ec5f92b85569bf", "prior adapter")
    need(sha256((old / "offline.py").read_bytes()).hexdigest() ==
         "0e3fc57a732b6e5657a888ad85459a760cb00d859ce76643ab0352cd13dcfb34", "prior setup")
    get = load("first/offline.py")["load_fixture"]
    # Redirect only the preserved script's relative dependencies.
    get.__globals__.update(HERE=HERE, FIXED=HERE.parents[1], TRIAL=HERE.parents[1] / "operator/trial01",
                           run_path=lambda path: run_path(str(old / "adapter.py")
                                              if Path(path) == HERE / "adapter.py" else path))
    assess, sample = get()
    need(assess(**sample)["status"] == "priced_fixture", "prior control")
    with localcontext() as ctx:
        ctx.prec = 1
        ctx.clear_flags()
        need(assess(**sample)["reason"] == "plan" and any(ctx.flags.values()), "prior precision")
    return True


def check():
    audit = guard_calls()
    prior = first()
    make = load("offline.py")["load_fixture"]
    assess, sample = make()
    saved = deepcopy(sample)
    counts = Counter()
    def trace(frame, event, arg):
        if event == "call" and frame.f_code.co_name in (
                "plan_and_limits", "reference_usdc", "rug_issues", "recent_sale", "_route",
                "measure", "parse_build", "validate_route_price", "route_risk"):
            counts[frame.f_code.co_name] += 1
    audit["evaluating"] = True
    try:
        sys.setprofile(trace)
        try:
            priced = assess(**sample)
        finally:
            sys.setprofile(None)
        need(priced == dict(status="priced_fixture", reason="after_cost_veto", synthetic=True,
                            authority=False, entry_input=400000, entry_nominal=400000,
                            entry_minimum=397000, reverse_input=397000, reverse_nominal=397000,
                            reverse_minimum=394023, assumed_fees_micro_usd=40000,
                            net_before_rent_micro_usd=354023, required_net_micro_usd=380000),
             "synthetic pair changed")
        need(counts == dict(plan_and_limits=1, reference_usdc=6, rug_issues=6, recent_sale=6,
                            _route=2, measure=2, parse_build=2, validate_route_price=2, route_risk=1),
             ("missing native checks", sorted(counts.items())))
        need(assess(**(sample | {k:json.dumps(sample[k], sort_keys=True)
                                 for k in ("entry", "reverse")})) == priced, "JSON controls")
        need(sample == saved, "mutated fixture")
        sample["reverse"]["inAmount"] = "400000"
        need(assess(**sample)["reason"] == "reverse" and assess(**saved) == priced, "seal alias")
        for precision in (1, 4, 6, 28):
            with localcontext() as ctx:
                ctx.prec, ctx.rounding = precision, ROUND_FLOOR
                ctx.clear_flags()
                need(assess(**saved) == priced and not any(ctx.flags.values()), "decimal leakage")
    finally:
        audit["evaluating"] = False
    result = dict(synthetic=priced, calls=dict(counts), low_precision_failure_reproduced=prior,
                  decimal_controls=4, input_mutation_refused=True)
    result["barriers"] = load("barriers/build.py")["check"]()
    result["critic"] = load("critic/check.py")["check"]()
    need(audit["denied"] == 0, "unexpected I/O")
    result["network_attempts"] = result["file_operations_during_assessment"] = 0
    return result


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
