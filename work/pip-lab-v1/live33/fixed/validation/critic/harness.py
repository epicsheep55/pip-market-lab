"""Independent synthetic challenge to the unmodified reference quote branch."""
from copy import deepcopy
from dataclasses import replace
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
PARITY = HERE.parent / "parity.py"
BEFORE = "66021f5718a1623592e0d68a2bb5556dbbdd68f938ff7a7c0578c7aa205f8216"


def need(ok, name):
    if not ok:
        raise ValueError(name)


def original():
    raw = (HERE / "BeforeHarness.txt").read_bytes()
    need(sha256(raw).hexdigest() == BEFORE, "first harness snapshot changed")
    if sha256(PARITY.read_bytes()).hexdigest() == BEFORE:
        return runpy.run_path(str(PARITY))
    # Preserve the first observations when the lead revises the synthetic harness.
    env = {"__file__": str(PARITY), "__name__": "isolated_parity"}
    exec(compile(raw, "BeforeHarness.txt", "exec"), env)
    return env


def probe(P):
    e = P["load"]()
    pairs = P["EXEC"]["check"]()
    pair = pairs["pair"]
    need(pair["synthetic"] is True and pair["authority"] is False and pair["decoder_stub"] is True,
         "fixture scope")
    plan = e["Plan"](.5, 1)
    plan51 = replace(plan, amount=.51)
    rows, saved = {}, {}
    model = P["M"]

    def publish(key, token, state, *, p=plan, review=1003., observed=1004., proof=None, risk=None):
        report = P["publication"](e, token, p, review=review, observed=observed)
        need(report["state"] == state and report["recent"] is (state == "recent"), key)
        need(not report["approvals"], key)
        if proof is not None:
            need(report["proof"] == proof, key + " proof")
        if risk is not None:
            need(bool(report["risk"]) is risk, key + " risk")
        status = deepcopy(e["scanner"]["read"](model["Virtual"]("status.json")))
        saved[key] = status
        row = status["scans"][0]
        need(row["reference_only"] is True, key + " reference")
        if state == "failed":
            need(report["proof"] and not report["coverage"] and report["failed"] == 1
                 and report["complete"] == report["deadline"] == 0
                 and "quote_at" not in row and "exit_quote_at" not in row, key + " cleared")
        else:
            need(report["coverage"] and report["complete"] == 1 and report["failed"] == 0
                 and report["deadline"] == 1060., key + " retained")
        rows[key] = [state, report["coverage"], bool(report["risk"]), report["deadline"]]

    cost_floor = 475_000 + int(Decimal(str(plan.gas_usd)) * 2_000_000)
    need(cost_floor == 515_000, "cost threshold")
    tokens = {method:P["candidate"](e, pair, method) for method in ("Order", "Build")}
    for method, token in tokens.items():
        tag = method + "_"
        need((token.quote_at, token.exit_quote_at, token.entry_quote_raw, token.return_quote_raw)
             == (1000., 1002.1, 500000, 492529), "measurement changed")
        publish(tag+"original", token, "recent", proof="", risk=True)
        publish(tag+"inclusive", token, "recent", observed=1060., proof="", risk=True)
        publish(tag+"expired", token, "expired", observed=1060.125, proof="", risk=True)
        publish(tag+"stale_rechecked", token, "failed", review=1060.125, observed=1061.,
                proof="Entry quote expired or missing")
        publish(tag+"pool_change", replace(token, pair="changed_pool"), "failed",
                proof="Token or pool differs from the quote")
        publish(tag+"new_plan", token, "failed", p=plan51, proof="Quoted size changed")
        publish(tag+"missing_status", replace(token, quote_status=""), "failed",
                proof="Missing full entry and exit quotes")
        cleared = P["refresh"](e,token,plan,amount=.51,approved=True)
        publish(tag+"cleared_size",cleared,"failed",p=plan51,proof="Quoted size changed")
        for failure in ("buy_refused", "sale_refused"):
            publish(tag+failure, P["candidate"](e, pairs[failure], method), "failed")
        # Counterfactual minima isolate the mathematical cutoffs only.
        cutoff = replace(token, return_quote_raw=cost_floor, impact_pct=1.)
        publish(tag+"equal_cutoffs",cutoff,"recent",proof="",risk=False)
        publish(tag+"one_unit_short",replace(cutoff,return_quote_raw=cost_floor-1),
                "recent",proof="",risk=True)
        publish(tag+"above_impact",replace(cutoff,impact_pct=1.000001),"recent",proof="",risk=True)

    b, o = tokens["Build"], tokens["Order"]
    diagnostics = {}
    for suffix, rate in (("changed",1.001),("missing",None)):
        reference = P["refresh"](e,b,plan,approved=False,current=rate)
        need(reference == b, "reference no longer retains quote")
        reason = P["diagnostic"](e,"Build",reference,plan,1003.,rate)
        expected = "rate_changed" if rate else "current_rate_unverified"
        need(reason == expected, "diagnostic")
        diagnostics[suffix] = reason
        publish("reference_"+suffix, reference, "recent", proof="", risk=True)
        corrected = e["check_preview_rate"](reference, rate)
        need(not corrected.quote_full and all(getattr(corrected,k) is None for k in
            ("entry_quote_raw","tokens_quote_raw","return_quote_raw","quote_at","exit_quote_at",
             "quote_usdc_price","impact_pct")), "rate correction left stale fields")
        publish("rechecked_"+suffix, corrected, "failed")
        need(P["refresh"](e,b,plan,approved=True,current=rate)==corrected, "approved comparison")
        need(P["refresh"](e,o,plan,approved=True,current=rate)==o, "unbound Order changed")
    need(saved["reference_changed"] == saved["Build_original"] == saved["reference_missing"],
         "reference publication differs")

    # The public status is a snapshot. Only a rebuilt row and monitor report failure.
    now = 1004.
    record = deepcopy(saved["Build_original"])
    group = {"status.json":record, "guardian.json":dict(pid=1,supervisor_pid=2,guardian_id="test",
             state="running",at=now), "supervisor.json":dict(pid=2,guardian_pid=1,worker_pid=3,
             guardian_id="test",run_id="synthetic",state="running",at=now)}
    env = e["scanner"]
    env["read"] = lambda p:group[p.name]
    checks = {}

    def observe(name, state, recompute=False):
        if recompute:
            record["quote_monitor"] = e["summarize_quotes"](record)
        result = env["health"](model["Virtual"](), now=now)
        need(result["jupiter_quote_state"] == state and result["jupiter_recent_quotes"]
             is (state=="recent"), name)
        checks[name] = state

    observe("old_publication_after_correction", "recent")
    record["scans"] = deepcopy(saved["rechecked_changed"]["scans"])
    observe("row_only_update", "invalid")
    observe("corrected_publication", "failed", True)
    record["scans"].append(deepcopy(saved["Order_original"]["scans"][0]))
    observe("failed_build_and_valid_order", "recent", True)
    m = record["quote_monitor"]
    need((m["failed"],m["complete"],m["requested"],m["fresh_until"]) == (1,1,2,1060.), "mixed")
    del record["scans"][0]["quote_status"]
    observe("mixed_missing_failure_reason","invalid")
    record["scans"] = deepcopy(saved["Build_original"]["scans"])
    record["quote_monitor"] = deepcopy(saved["Build_original"]["quote_monitor"])
    del record["scans"][0]["exit_quote_at"]
    observe("missing_exit_clock","invalid")
    del record["quote_monitor"]
    observe("missing_monitor","legacy_unverified")
    return dict(publications=rows,diagnostics=diagnostics,observations=checks,
                plan51_display_amount=saved["Build_new_plan"]["scans"][0]["amount"],
                fields=["state","coverage","risk_blocked","deadline"])


def verify():
    result = probe(original())
    need(result == json.loads((HERE / "Harness.json").read_bytes()), "reference evidence changed")
    return len(result["publications"]) + len(result["observations"])


if __name__ == "__main__":
    print(verify())
