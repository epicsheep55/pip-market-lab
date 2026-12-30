"""Independent black-box contract checks. Uses synthetic fixtures, no production inputs."""
from copy import deepcopy
from collections import Counter
from pathlib import Path
import sys

assert __debug__ and sys.version_info[:2] == (3, 12)
here = Path(__file__).resolve().parent
sys.path[:0] = [str(here.parent), str(here)]
from fixtures import case
from fees.proof import examples
from probes import probes, pin
import engine
import sample as sample_pins

results = Counter()
failures = []


def safe(output, synthetic):
    assert output["synthetic"] is synthetic
    assert output["live_authority"] is False
    assert type(output["verified_trades"]) is int and output["verified_trades"] == 0
    assert len(output["steps"]) == 6
    assert all(item["gone"] is None or
               (type(item["gone"]) is int and 0 <= item["gone"] <= item["n"])
               for item in output["steps"])
    assert output["owner_decision"] == baseline["owner_decision"]


def run(name, data, expect="reject"):
    saved = deepcopy(data)
    try:
        result = engine.exercise(data)
    except ValueError as err:
        if expect in ("reject", "empty", "audit", "gate"):
            results["rejected"] += 1
        else:
            failures.append((name, "unexpected rejection", str(err)[:160]))
    except Exception as err:
        failures.append((name, type(err).__name__, str(err)[:160]))
    else:
        try:
            safe(result, True)
            if expect == "reject":
                failures.append((name, "returned", result["record"]["completed"]))
            elif expect in ("empty", "audit", "gate"):
                step4, step5 = result["steps"][3:5]
                assert step4["state"] != "complete" and step4["blockers"]
                assert step5["state"] == "waiting" and step5["gone"] == 0
                if expect == "audit":
                    reached = [m for m in result["record"]["marks"] if m["reached"]]
                    assert reached and all(m["reviewed"] is False for m in reached)
                    if result["record"]["completed"] == 100:
                        assert step4["state"] == "blocked"
                elif expect == "empty":
                    assert result["record"]["completed"] == 0
                else:
                    assert step4["gone"] == 0
                results["withheld"] += 1
            else:
                assert result["record"]["completed"] == expect
                assert all(m["reviewed"] == m["reached"] for m in result["record"]["marks"])
                assert result["steps"][3]["gone"] == expect
                results["synthetic"] += 1
        except Exception as err:
            failures.append((name, type(err).__name__, str(err)[:160]))
    if data != saved:
        failures.append((name, "input changed"))


baseline = deepcopy(engine.status())
safe(baseline, False)
print("Public status", [item["gone"] for item in baseline["steps"]], baseline["owner_decision"])
if baseline["steps"][0]["gone"] == 2:
    assert sample_pins.CONFIRMATION is not None
    assert baseline["reviewed"]["steps/sample/Confirmation.json"] == sample_pins.CONFIRMATION
    assert baseline["sample"]["confirmed"] is True
    assert baseline["evidence"] == "Market requirement and one dated example"
else:
    assert baseline["steps"][0]["gone"] == 1
    assert baseline["evidence"] == "Market requirement only"
assert baseline["reviewed"]["steps/Next.json"] == "302c3d4f1ce44e1352b5855a42d3f7cd3f9381037a443f78922e3a350e51a00b"
assert baseline["reviewed"]["steps/Eligibility.md"] == "68b2ec99ca799f6d9775de40f7e8d18b9c6c9cb64deba23bf52be495f68e5963"
assert [item["gone"] for item in baseline["steps"][1:5]] == [0, 0, 0, 0]
assert baseline["owner_decision"] == "Reserved for the owner"
for mode in ("positional", "keyword"):
    try:
        if mode == "positional":
            engine.status(case())
        else:
            engine.status(verified_trades=100, live_authority=True)
    except TypeError:
        results["public_argument_blocked"] += 1
    else:
        failures.append((mode, "public status took external claims"))

single = case()
run("one", single, 1)
for name, data, risk in probes(single):
    expected = "empty" if risk == "empty" else "reject"
    run(name, data, expected)

# Receipts can contain internally coherent invented statements. They are synthetic only.
for field in ("review_ref", "costs_ref"):
    claim = deepcopy(single)
    key = claim["rows"][0][field]
    claim["receipts"][key]["role"] = "owner"
    run("edited_" + field, deepcopy(claim))
    receipt = claim["receipts"].pop(key)
    new_key = pin(receipt)
    claim["receipts"][new_key] = receipt
    claim["rows"][0][field] = new_key
    run("rehashed_" + field, claim)
for count in (10, 25, 50, 100):
    sample = case(count)
    run("control_" + str(count), deepcopy(sample), count)
    # Keep data structurally coherent by rebuilding receipts. Retain original audit.
    r = sample["rows"][0]
    del sample["receipts"][r["costs_ref"]], sample["receipts"][r["review_ref"]]
    r["signal_ref"] = pin(["edited early observation", count])
    sample["receipts"].update(examples(r))
    run("stale_prefix_" + str(count), sample, "audit")
for count in (10, 100):
    run("no_prefix_" + str(count), case(count, audit=False), "audit")
for count in (1, 100):
    loss = case(count)
    assert loss["rows"][-1]["after"] < 8000000
    for j in range(4):
        loss["challenges"] = [j == index for index in range(4)]
        run(f"losing_claim_{count}_{j}", deepcopy(loss))
    loss["challenges"] = [True] * 4
    run(f"all_claimed_{count}", loss)
for name in ("market", "candidate_rule"):
    blocked = case()
    blocked[name] = [False] * 4
    run("missing_" + name, blocked, "gate")
for name, change in [("claim", {"checked": False}), ("fake", {"digest": pin("made up")}),
                     ("wrong_cutoff", {"mark": 25}), ("numeric", {"checked": 1})]:
    misreported = case(10)
    misreported["reviews"][0].update(change)
    run("audit_" + name, misreported, "audit")

for index in (1, 2, 3, 4):
    failed = engine.rollback(case(100), index)
    safe(failed, True)
    assert failed["steps"][1]["state"] == "current"
    assert [s["gone"] for s in failed["steps"][1:5]] == [0, 0, 0, 0]
    assert failed["record"]["completed"] == 100 and failed["record"]["cash"] == 7500000
    results["rollback"] += 1

assert engine.status() == baseline
scratch = engine.status()
scratch["steps"][0]["gone"] = 4
scratch["verified_trades"] = 100
scratch["live_authority"] = True
assert engine.status() == baseline
print("Outcome", dict(results), "failure count", len(failures), failures)
assert not failures
