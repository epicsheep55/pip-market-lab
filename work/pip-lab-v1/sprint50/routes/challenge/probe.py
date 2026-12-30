"""Read-only PIP-332 counterexample. No network client, app imports, or current observations."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
EXEC = LAB / "progress50/execution"
PINS = {
    "sprint50/routes/challenge/Plan.md": "b1652fa3a4e79bdfd218b20786d0a1d7546c208b64f3dbc8ed033cd4b27e8b54",
    "progress50/execution/round49/fixtures.py": "6036d60242e02163556bf0892a4e6406b1cc75530f5e68600456ea1898f0a786",
    "progress50/execution/round49/Pins.json": "6cf8a11674baae13dadd41a8de3ef53fdb70e63d58033a497e984be4630ee2b9",
    "progress50/execution/round57/adapter.py": "b3b7a65f55a0419829fcdcab73f38f8fc5d854da06fc922939f4469500a0ef83",
    "live33/fixed/routing/control/dispatcher.py": "0cf3d80ac1f59472fdd3fc8836aae873f0e2cf7e9f754a34a50eab06a34f3af9",
    "live33/fixed/operator/trial01/live/admission.py": "c6e65e06425a792cb4315f7a3ccafe2fad88067b3f2ded445ea864de45ec59ea",
}


def need(ok, what):
    if not ok:
        raise RuntimeError(what)


def prepare():
    need(sys.version_info[:2] == (3, 12), "Python 3.12 required")
    for name, digest in PINS.items():
        path = LAB / name
        need(path.resolve() == path and sha256(path.read_bytes()).hexdigest() == digest, name)
    # The adapter verifies its own staged source and executes only local field predicates.
    return (runpy.run_path(str(EXEC / "round49/fixtures.py")),
            runpy.run_path(str(EXEC / "round57/adapter.py")))


def original(f, label, buy, sale, back, begin, offset):
    t = f["fixture"]()
    t["batch"] = label
    t["candidates"] = t["candidates"][:1]
    t["events"] = t["events"][:2]
    t["candidates"][0]["back"] = back
    for e, out, minimum, start in zip(t["events"], (buy, sale), (992600, back),
                                      (begin, begin + offset), strict=True):
        q = json.loads(e["body"])
        q.update(outAmount=str(out), otherAmountThreshold=str(minimum))
        q["routePlan"][-1]["swapInfo"]["outAmount"] = str(out)
        e.update(start_ms=start, end_ms=start + 100, body=f["wire"](q))
    return t


def splice(first, second, claim):
    t = deepcopy(first)
    t["batch"] = claim
    t["events"][1] = deepcopy(second["events"][1])
    t["candidates"][0]["back"] = second["candidates"][0]["back"]
    return t


def independent(t):
    # Six token decimals, $0.50 per whole token, $1.00 per USDC, all fictional.
    b, s = t["events"]
    required, slack = [], []
    for event, reference in ((b, 1000000), (s, 496300)):
        d = json.loads(event["body"])
        out, minimum = int(d["outAmount"]), int(d["otherAmountThreshold"])
        need(d["slippageBps"] == event["slip_bps"] == 74 and d["priceImpact"] == .25, "profile")
        need(97 * reference <= 100 * minimum <= 100 * out <= 103 * reference, "market bounds")
        need(9925 * out <= 10000 * minimum and abs(10000 * minimum - 9926 * out) < 10000,
             "source rounding")
        required.append((9926 * out + 9999) // 10000)
        slack.append(minimum - required[-1])
    need(b["raw"] == 500000 and s["raw"] == int(json.loads(b["body"])["otherAmountThreshold"])
         == 992600 and (b["src"], b["dst"]) == (s["dst"], s["src"]), "lot binding")
    chronology = (b["start_ms"] <= b["end_ms"] <= s["start_ms"] <= s["end_ms"] < 20000
                  and s["start_ms"] - b["start_ms"] >= 2100 and s["end_ms"] - b["start_ms"] <= 12000)
    return dict(integer_ceilings=required, raw_slack=slack, relative_order_ok=chronology,
                exact_bodies_and_order=chronology and min(slack) >= 0,
                minimum_micro_usdc=t["candidates"][0]["back"])


def run():
    f, reader = prepare()
    seal = reader["OLD"]["seal"]
    adapt = reader["adapt"]
    archive = json.loads((EXEC / "round49/Pins.json").read_text(encoding="utf-8"))
    controls = {}
    for name, t, _ in f["examples"]():
        if name in ("cold", "cold_higher", "warm_nonfinite", "original_sale_retry"):
            answer = adapt(t, archive[name])
            row = answer["rows"][2]
            need(row["body_ok"] and not row["admissible"], "prior controls")
            controls[name] = {**row["amounts"], "phases": [e["phase"] for e in t["events"]
                                                         if e["candidate"] == "C"]}
    need(len(controls) == 4 and controls["cold"]["units"] == controls["cold_higher"]["units"]
         and controls["cold"]["back"] != controls["cold_higher"]["back"], "cold distinction")
    a = original(f, "A", 1000000, 490001, 486374, 0, 2500)
    b = original(f, "B", 1000001, 508000, 504241, 5000, 2500)
    c = original(f, "C", 1000000, 508000, 504241, 0, 7500)
    pins = {x["batch"]: seal(x) for x in (a, b, c)}
    trials = {"A": a, "B": b, "AB": splice(a, b, "A"), "BA": splice(b, a, "B"), "C": c}
    checks = {}
    for name, t in trials.items():
        facts = independent(t)
        result = adapt(t, seal(t))  # Structure only. This pin is supplied by the claimant.
        row = result["rows"][0] if result["rows"] else {}
        need(row.get("body_ok", False) == facts["exact_bodies_and_order"], "reader disagreement")
        need(not result["admissible"] and not result["trusted"] and not result["live_authority"]
             and result["verified_trades"] == result["calls"] == result["official_credit"] == 0,
             "permission boundary")
        facts.update(body_compatible=row.get("body_ok", False),
                     recorded_result=row["state"] if row.get("body_ok") else
                     (row.get("reasons") or result["reasons"])[0])
        checks[name] = facts
    need([k for k in trials if checks[k]["body_compatible"]] == ["AB", "C"], "failed hypothesis")
    need(checks["A"]["raw_slack"] == [0, -1] and checks["B"]["raw_slack"] == [-1, 0], "slack")
    need(splice(a, b, "C") == c, "control and relabeled mixture must coincide")
    # Compare both cross-pairs to each original using its own batch ID. A hash of
    # the combined fields cannot authenticate who supplied the original.
    altered = {}
    for label, x, y in (("AB", a, b), ("BA", b, a)):
        for claimed in ("A", "B"):
            t = splice(x, y, claimed)
            bound = adapt(t, pins[claimed])
            need(not bound["rows"] and bound["reasons"] == ["unbound_or_malformed"], "original binding")
            altered[label + "_as_" + claimed] = "held"
    need(all(seal(x) == pins[x["batch"]] for x in (a, b, c)), "original mutated")
    return dict(
        scenario="PIP-332 synthetic 50 cent Order attribution only",
        archived_comparisons=controls, cases=checks, original_trace_comparisons=altered,
        same_full_trace_after_relabel_as_C=True, gross_difference_micro_usdc=504241 - 486374,
        original_fingerprints=pins, inputs=PINS, script_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        independent_real_receipts=0, new_observations=0, priced_sales=0, credit=0, live_authority=False,
    )


if __name__ == "__main__":
    output = (json.dumps(run(), indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")
    if sys.argv[1:] == ["check"]:
        need((HERE / "Result.json").read_bytes() == output, "receipt mismatch")
        print("Four substitutions held. Two originals failed. Synthetic mixture and control agree.")
    elif not sys.argv[1:]:
        sys.stdout.buffer.write(output)
    else:
        raise SystemExit("Use no arguments or check")
