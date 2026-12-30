"""Replay the frozen reader fixtures through the proposed in-memory diagnostic.

Calls are entries into an inert supplier. The extra response failures are injected
before _route, without HTTP or any assertion about actual provider behavior.
"""
from __future__ import annotations

import ast
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "check.py"
CASES = {
    "control": ("pair", "none", "review", "unknown"),
    "before_exit": ("expired", "exit", "preflight", "unknown"),
    "after_exit": ("expired", "exit", "after_pair", "unknown"),
    "bad_basis": ("refused", "entry", "split_refused", "bps_null"),
    "alternatives": ("refused", "entry", "split_refused", "candidates_present"),
    "exit_basis": ("refused", "exit", "split_refused", "bps_null"),
}


def need(ok, message):
    if not ok:
        raise AssertionError(message)


def capture(code, detail, diagnostic, scenario, inject=None, elapsed=None, fault=None):
    legs, outputs = [], []
    common = dict(run=object(), ticket=object(), cycle=1, slot=1, source="build")
    target = "exit" if scenario == "exit_basis" else "entry"

    def instrument(program, env):
        exec(program, env)
        leg, supply, route, enrich = (env[k] for k in
                                     ("_leg", "_request", "_route", "enrich_quotes"))
        clock = env["time"].time

        async def record_leg(client, pace, candidate, src, dst, raw, **kw):
            side = "entry" if kw.get("entry") is None else "exit"
            if fault == "client" and side == target:
                client.auth = object()  # inert, triggers the local public-reader guard
            event = dict(common, asset=candidate.mint, pool=candidate.pair, side=side,
                         phase="preflight", debit=raw, minimum=None)
            legs.append(event)
            try:
                result = await leg(client, pace, candidate, src, dst, raw, **kw)
                need(result[0] == event["at"], "start time drift")
                event.update(phase="accepted", minimum=result[1])
                return result
            finally:
                event["end"] = clock()
                event.setdefault("at", event["end"])

        async def record_supply(*args, **kw):
            event = legs[-1]
            event.update(phase="request", at=clock())
            data = await supply(*args, **kw)
            if elapsed is not None:
                await env["asyncio"].sleep(6 if event["side"] == "entry" else elapsed - 6)
            if inject and event["side"] == inject[0]:
                # The fixture has a bad split. The supplier rejects first.
                event["phase"] = inject[1]
                raise env["Unavailable"]("stale or invalid response")
            if fault and event["side"] == target:
                if fault in ("invalid endpoint", "rate limited", "on cooldown"):
                    raise env["Unavailable"](fault)
                step, = data["routePlan"]
                if fault != "split_and_pool":
                    step["bps"] = 10000
                if fault in ("pool", "split_and_pool"):
                    step["swapInfo"]["ammKey"] = "other-pool"
                if fault == "second_split":
                    step["candidateSwaps"] = [{}]
                if fault == "estimate":
                    def over_limit(*args, **kwargs):
                        raise env["route_preview"].ImpactLimit(
                            "Jupiter estimate · Impact 1.50% exceeds the 1% cap")
                    env["route_preview"].measure = over_limit
            return data

        def record_route(candidate, data, *args):
            event = legs[-1]
            event["phase"] = "route"
            try:
                return route(candidate, data, *args)
            except env["Unavailable"] as exc:
                if str(exc) == "unsupported route split":
                    step, = data["routePlan"]
                    # This direct edge is identified before checking the pool.
                    info = step["swapInfo"]
                    audited = candidate.mint in (info["inputMint"], info["outputMint"])
                    if fault == "split_and_pool":
                        need(audited and info["ammKey"] != candidate.pair, "legacy hop witness")
                    event.update(phase="split_refused",
                                 split=diagnostic["observe_split"](step, audited))
                raise

        async def record_enrich(client, candidate, plan, **kw):
            result = await enrich(client, candidate, plan, **kw)
            outputs.append((plan, result))
            return result

        env.update(_leg=record_leg, _request=record_supply, _route=record_route,
                   enrich_quotes=record_enrich)

    # Scope instrumentation to the frozen fixture's isolated function namespace.
    runner = run_path(str(FIXTURE), init_globals={"exec": instrument})["run"]
    replay = runner(code, scenario, detail)
    (plan, row), = outputs
    review = max(1003, legs[-1]["end"] + 1)
    scan = dict(common, asset=row.mint, pool=row.pair, plan_amount=plan.amount,
                reference_only=True, review_at=review, published_at=review + 1, observed_at=review + 2,
                quote_status="Two-way quote checked" if row.quote_full else row.quote_status,
                quote_coverage=row.quote_full, status_quote_at=row.quote_at,
                status_exit_quote_at=row.exit_quote_at)
    for key in ("quote_full", "impact_pct", "quote_usdc_price", "quote_mint_in_scope", "quote_pool", "quote_at",
                "exit_quote_at", "entry_quote_raw", "tokens_quote_raw", "return_quote_raw"):
        scan[key] = getattr(row, key)
    return scan, legs, replay


def failed_priority_guard(legs, label):
    """Original one-way check for these two labels, retained as a negative control."""
    last = legs[-1]["end"]
    if label == "pair_expired":
        need(last > legs[0]["at"]+12, "legacy timeout")
    return "expired"


def check():
    need(sha256(FIXTURE.read_bytes()).hexdigest() ==
         "1fbd893fe0bf745fb990f46a433660ae2821f3505cf9ff20b51e65b9d1242ee6", "fixture drift")
    fixture = run_path(str(FIXTURE))
    fixture["check"]()  # Proves source and predicate pins and uninstrumented outcomes.
    diagnostic = run_path(str(HERE.parent / "diagnostic.py"))
    extract = diagnostic["extract"]
    detail = run_path(str(fixture["DETAIL"]))["split_detail"]
    names = {"_raw", "_route", "_leg", "clear_quote", "enrich_quotes"}
    defs = [n for n in ast.parse(fixture["ENTRY"].read_bytes()).body if getattr(n, "name", "") in names]
    code = compile(ast.Module(defs, type_ignores=[]), "<isolated replay>", "exec")
    for case, expected in CASES.items():
        scan, legs, replay = capture(code, detail, diagnostic, case)
        need(replay == fixture["run"](code, case, detail), "observer changed outcome")
        out = extract(scan, legs)
        need(tuple(out[k] for k in ("result", "leg", "stage", "split")) == expected, case)
        need(out["hop"] == ("audited" if replay[3] else "unknown"), "hop drift")
        need(out["identity_matched"] and out["entry_called"] and
             out["exit_called"] == out["quantity_matched"] == (replay[1] == 2), "stage drift")
        need(out["pair_fresh_at_review"] == out["both_clocks_matched"] ==
             out["fresh_at_observation"] == (case == "control"), "failed pair reused")
        if replay[3]:
            unknown = extract(scan, legs[:-1] + [dict(legs[-1], split=None)])
            need(unknown["result"] == "refused" and unknown["split"] == unknown["hop"] ==
                 "unknown", "split guessed without predicate")

    injections = {
        "age_over_limit": "expired", "transfer_expired": "expired",
        "clock_invalid": "stale_or_invalid", "header_invalid": "stale_or_invalid",
        "request": "stale_or_invalid",
    }
    masked = 0
    for side, case, starts in (("entry", "bad_basis", 1), ("exit", "exit_basis", 2)):
        for phase, result in injections.items():
            scan, legs, replay = capture(code, detail, diagnostic, case, (side, phase))
            need(replay == (side + " stale or invalid response", starts, starts - 1, []),
                 "stale fixture reached route validation")
            out = extract(scan, legs)
            need((out["result"], out["leg"], out["stage"], out["split"], out["hop"]) ==
                 (result, side, phase, "unknown", "unknown"), "first refusal lost")
            forged = legs[:-1] + [dict(legs[-1], split=("bps_null", "audited"))]
            need(extract(scan, forged)["result"] == "invalid", "unreached split accepted")
            masked += 1

    # After both legs, the round-trip limit fires before the final market check.
    # At 12 s the final check is reached. At 12.1 s the old guard accepted both labels.
    labels = ("exit expired market evidence", "exit expired round trip")
    reasons = ("exit_market_expired", "pair_expired")
    for i, elapsed in enumerate((12, 12.1)):
        scan, legs, replay = capture(code, detail, diagnostic, "after_exit", elapsed=elapsed)
        need(replay == (labels[i], 2, 2, []), "precedence in trial")
        out = extract(scan, legs)
        need(out["result"] == "expired" and out["reason"] == reasons[i], "pair timeout lost")
        swapped = dict(scan, quote_status=labels[1-i])
        need(extract(swapped, legs)["result"] == "invalid", "wrong expiry cause accepted")
        if i:
            need(all(failed_priority_guard(legs, reason) == "expired" for reason in reasons),
                 "legacy counterexample lost")
    swaps = run_path(str(HERE / "swaps.py"))["check"](capture, code, detail, diagnostic)
    return dict(original_replays=len(CASES), split_refusals_preserved=3, adverse=swaps,
                expiry_stages=["preflight", "after_pair"], injected_first_failures=masked,
                unobserved_splits_rejected=masked, delayed_label_swaps_rejected=2,
                legacy_false_attributions=1, external_requests=0, provider_delivery_verified=False)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))

