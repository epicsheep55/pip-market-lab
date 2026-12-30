"""Read-only recreation of PIP-533. All inputs are fictional."""
from copy import deepcopy
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

ROOT = Path(__file__).resolve().parent


def module(name):
    return run_path(str(ROOT / name))


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def sha(name):
    return sha256((ROOT / name).read_bytes()).hexdigest()


def build():
    assert sha("Plan.md") == "ca161dc6c7dad369e3066cf95ec35c845832bfa6fad2e335d88d30b5c070234c"
    assert sha("model_v1.py") == "5729d3802fc09ad5ac8a14ca4a0af2ad1704e3d78a79048fff665eedeaf6b0ed"
    assert sha("Example.json") == "3b426096cd904c4c5cda866eee3f4212ed493036f3b9928a200d9b3fae861f7a"
    old, current = module("model_v1.py")["scenario"], module("model.py")["scenario"]
    cli = module("calculator.py")
    proof = module("reversal/proof.py")["check"]
    critic = module("critic/proof.py")["check"]
    for fn in (old, current):
        assert proof(fn) == 8 and critic(fn) == 135
    assert module("critic/cap.py")["check_v2"](old, current) == 8
    example = json.loads(read("Example.json"))
    assert json.loads(cli["calculate"](read("Example.json")))["net_cash"] == "26.4"
    for bad in ('{"terms":{},"terms":{},"rows":[],"as_of":1}', '{}',
                read("Example.json").replace('"20"', '"20","share_pct":"20"')):
        try:
            cli["calculate"](bad)
        except ValueError:
            continue
        raise AssertionError("accepted ambiguous JSON")
    cases = []
    for base in ("gross", "net"):
        for condition in ("all_paid", "final_due_later", "final_paid_late", "middle_overdue",
                          "middle_defaulted", "all_defaulted", "zero_sales", "cap_100"):
            spec = deepcopy(example)
            rows, terms = spec["rows"], spec["terms"]
            terms["base"] = base
            if condition.startswith("final"):
                late = condition == "final_paid_late"
                rows[2].update(due=4, paid_at=4 if late else None)
                spec["as_of"] = 4 if late else 3
            if condition.startswith("middle"):
                rows[1].update(paid_at=None, default_at=2 if condition == "middle_defaulted" else None)
            if condition == "all_defaulted":
                for row in rows:
                    row.update(paid_at=None, default_at=row["due"])
            if condition == "zero_sales":
                for row in rows:
                    row.update(gross="0", refunds="0", exclusions="0", paid_at=None)
            if condition == "cap_100":
                terms["cap"] = "100"
            original_spec = deepcopy(spec)
            result = current(**spec)
            assert spec == original_spec
            assert result["actual_profit"] is None and result["hypothetical"] is True
            assert result["net_cash"] == result["surplus"] - result["outlay_gap"]
            assert result["cash_received"] == sum(line["cash_received"] for line in result["details"])
            assert result["cash_received"] - result["initial_outlay"] == result["net_cash"]
            assert result["recovered_face"] + result["face_gap"] == 100
            assert result["gross_payment_needed_for_outlay"] == F(5050, 49)
            if condition == "cap_100":
                assert result["paid_base_needed_for_outlay"] is None and result["net_cash"] == -3
            else:
                assert result["paid_base_needed_for_outlay"] == F(252500, 49)
            if condition in ("zero_sales", "all_defaulted"):
                assert result["cash_received"] == 0 and result["net_cash"] == -101
            if condition in ("all_paid", "final_paid_late"):
                assert result["outlay_recovered_at"] == spec["as_of"] and result["surplus"] == F("26.40")
            keys = ("as_of", "gross_paid", "collection_fee", "cash_received", "recovered_face",
                    "outlay_gap", "surplus", "net_cash", "outlay_recovered_at")
            cases.append(dict(basis=base, condition=condition, **{k: result[k] for k in keys}))
    edge = []
    for base in ("5153.06", "5153.07"):
        first = dict(example["rows"][0], gross=base, refunds="0", exclusions="0")
        net = current(dict(example["terms"], periods=1), [first], 1)["net_cash"]
        assert net == F(base) * F(49, 2500) - 101
        edge.append({"paid_base": base, "net_cash": net})
    assert edge[0]["net_cash"] < 0 < edge[1]["net_cash"]
    result = dict(fictional=True, actual_profit=None, currency="USD",
                  terms="Example.json", comparison="No currency rounding. Fractions are exact.",
                  income_fraction_of_paid_base_after_collection="0.0196",
                  minimum_paid_base_for_recovery="252500/49", edge=edge, cases=cases,
                  checks=dict(independent=8, adversarial=135, correction=8, json_rejections=3))
    return json.loads(json.dumps(result, default=cli["exact"]))


if __name__ == "__main__":
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated
            and sys.flags.no_site and sys.dont_write_bytecode):
        raise SystemExit("Use Python 3.12 -B -I -S")
    files = json.loads(read("Release.json"))["files"]
    for filename, expected in files.items():
        assert sha(filename) == expected, filename
    owners = json.loads(read("Owners.json"))
    assert len(owners) == 3 and all(o["file"] in files for o in owners)
    report = build()
    assert report == json.loads(read("Result.json"))
    print(json.dumps(dict(ok=True, fictional_cases=len(report["cases"]), checks=report["checks"])))
