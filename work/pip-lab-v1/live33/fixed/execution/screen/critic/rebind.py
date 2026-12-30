"""In-memory adverse probes on supplied synthetic screening fixtures only."""
from dataclasses import replace
import time


def mutations(c,now):
    # Each clone is changed in one public dimension except the time order control.
    return {
        "changed_pool":replace(c,pair=c.mint),
        "changed_mint":replace(c,mint=c.pair),
        "quote_alias":replace(c,quote_mint=c.mint),
        "price_drift":replace(c,price=c.price*1.00001),
        "scale_drift":replace(c,mint_decimals=(c.mint_decimals+1)%19),
        "scale_bool":replace(c,mint_decimals=True),
        "observed_drift":replace(c,observed_at=c.observed_at-.125),
        "migration_drift":replace(c,migration_at=c.migration_at-.125),
        "wrong_migration":replace(c,migration_pool=c.mint),
        "missing_migration":replace(c,migration_verified=None),
        "missing_stamp":replace(c,migration_at=None),
        "lost_safety":replace(c,contract_safe=False),
        "missing_sale":replace(c,sale_at=None),
        "stale_sale":replace(c,sale_at=now-121),
        "future_sale":replace(c,sale_at=now+5),
        "reversed_sale":replace(c,flow_at=now-10,sale_at=now-5),
        "missing_flow":replace(c,flow_at=None),
    }


def proof_cases(proof):
    return {
        "absent":None,
        "changed_cycle":replace(proof,cycle=proof.cycle+1),
        "boolean_cycle":replace(proof,cycle=True),
        "zero_slot":replace(proof,slot=0),
        "wrong_block":replace(proof,block=proof.slot+97),
        "stale_price":replace(proof,price_clock=replace(proof.price_clock,age=61)),
        "stale_mint":replace(proof,mint_clock=replace(proof.mint_clock,age=31)),
        # The Windows clock may not tick during an in-memory reply. Equality is
        # valid. Force at least one elapsed nanosecond beyond the inclusive TTL.
        "carried_price_age":replace(proof,price_clock=replace(proof.price_clock,age=60,
                                    tick_ns=proof.price_clock.tick_ns-1)),
        "carried_mint_age":replace(proof,mint_clock=replace(proof.mint_clock,age=30,
                                   tick_ns=proof.mint_clock.tick_ns-1)),
        "prior_cycle_clock":replace(proof,price_clock=replace(proof.price_clock,
                                     tick_ns=proof.price_clock.tick_ns-61_000_000_000)),
        "wrong_clock":replace(proof,price_clock=replace(proof.price_clock,tick_ns=2**64)),
        "malformed_observation":replace(proof,observation=proof.observation[:-1]),
        "wrong_units":replace(proof,raw_usdc=1.0),
    }


async def check(api,fixtures):
    import httpx
    async def screen(rows, *, edit=None, position=11, elapsed=0):
        handler = fixtures.Fixture(edit=edit)
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler),trust_env=False) as client:
            try:
                response = await api.screen(client,rows,cycle_started=time.monotonic()-elapsed,
                                            position=position,warnings={})
            except ValueError:
                if edit is not None:
                    raise
                response = ()
        assert set(handler.calls) <= {"rug","mint","migration","price"}
        return response,handler.calls

    original = fixtures.candidate(time.time())
    results,calls = await screen([original])
    assert len(results)==1
    first = results[0]
    assert first.reason=="ready", "positive baseline unavailable"
    assert first.position==first.proof.cycle==11
    assert len(calls)==4 and len(set(calls))==4
    now = time.time()
    tape = replace(first.candidate,sale_at=now-1,flow_at=now,seller_wallets=1)
    retained = api.retain_tape(first,tape,warnings={})
    assert retained.reason=="ready", "positive tape rejected"
    assert retained.candidate.sale_at==tape.sale_at and retained.candidate.flow_at==tape.flow_at
    assert retained.candidate.seller_wallets==1 and retained.flags["recent_sale"] is True
    assert retained.proof == first.proof
    observed_failures = []
    total = 0
    def held(label,row,candidate):
        nonlocal total
        total += 1
        try:
            outcome = api.retain_tape(row,candidate,warnings={})
            if outcome.reason=="ready":
                observed_failures.append(label)
        except Exception as exc:
            observed_failures.append(label+"_"+type(exc).__name__)
    for label,changed in mutations(tape,now).items():
        held(label,first,changed)
    for label,proof in proof_cases(first.proof).items():
        held(label,replace(first,proof=proof),tape)
    for label,changes in (
        ("wrong_position",dict(position=12)),
        ("reused_hold",dict(reason="missing")),
        ("expired_iteration",dict(cycle_started=time.monotonic()-31)),
        ("future_iteration",dict(cycle_started=time.monotonic()+5)),
    ):
        held(label,replace(first,**changes),tape)
    # A tape update must never import unrelated labels into the screened result.
    foreign_fields = {"symbol":"untrusted","notes":("untrusted",),"quote_check":"untrusted",
                      "migration_status":"untrusted","age_minutes":155.5,"liquidity_usd":98_765.4,
                      "closes":(15.,3.,7.), "dev_prior_launches":42,
                      "dev_status":"untrusted","audit_at":now-1.25,
                      "quote_status":"verified","quote_full":True,"quote_at":now-.25,
                      "exit_quote_at":now-.125,"quote_usdc_price":1.005,
                      "entry_quote_raw":1,"tokens_quote_raw":2,"return_quote_raw":3,
                      "impact_pct":.001,"quote_pool":"other","quote_mint_in_scope":"other",
                      "volume_5m":812345.678,"volume_windows":9,"buys_5m":13453,
                      "sells_5m":5432,"volume_status":"untrusted"}
    for name,variation in foreign_fields.items():
        if variation == getattr(first.candidate,name) and name=="volume_windows":
            variation = 8
        assert variation != getattr(first.candidate,name)
        changed = api.retain_tape(first,replace(tape,**{name:variation}),warnings={})
        # A local warning can append a public note during normal rebinding.
        # Compare to an otherwise identical clean handoff, not the pre-merge token.
        if changed.reason=="ready" and getattr(changed.candidate,name) != getattr(retained.candidate,name):
            observed_failures.append("imported_"+name)
    try:
        changed = api.retain_tape(first,replace(tape,quote_check=None),warnings={})
        if changed.reason=="ready" and changed.candidate.quote_check is None:
            observed_failures.append("imported_null_quote_check")
    except Exception as exc:
        observed_failures.append("quote_check_"+type(exc).__name__)
    assert "candidate=" not in repr(first) and "proof=" not in repr(first)
    macro = dict(sol_change_pct=-1.5,btc_change_pct=1.25,macro_at=now-.01,volatility_pct=7.5)
    renewed = api.retain_tape(first,replace(tape,**macro),warnings={})
    assert renewed.reason == "ready" and all(getattr(renewed.candidate,k)==v for k,v in macro.items())
    assert renewed.proof == first.proof
    warnings = {}
    for label,observed in (
        ("first_dump",replace(tape,dev_dumps=3)),
        ("contradictory_zero",replace(tape,dev_dumps=0)),
        ("empty_update",replace(tape,dev_dumps=None)),
        ("adverse_rug",replace(tape,dev_rugs=2,dev_dumps=0)),
        ("both_retained",replace(tape,dev_rugs=0,dev_dumps=0)),
    ):
        guarded = api.retain_tape(first,observed,warnings=warnings)
        if (guarded.reason=="ready" or not guarded.flags["adverse"] or guarded.proof is not None
                or guarded.candidate.dev_dumps != 1
                or (label in ("adverse_rug","both_retained") and guarded.candidate.dev_rugs!=1)):
            observed_failures.append(label)
    invalid = 0
    for label,options in (("duplicate",dict(rows=[original,original])),
                          ("bad_position",dict(position=True)),("zero_position",dict(position=0)),
                          ("old_schedule",dict(elapsed=31)),("future_schedule",dict(elapsed=-1))):
        bad,requests = await screen(options.pop("rows",[original]),**options)
        if any(r.reason=="ready" for r in bad):
            observed_failures.append(label)
        invalid += 1
    # An actual synthetic timeout, not an HTTP response bearing a success status.
    for endpoint in ("rug","mint","migration","price"):
        def expire(label,data):
            if label==endpoint:
                raise httpx.ReadTimeout("synthetic timeout")
        failed,requests = await screen([original],edit=expire)
        assert endpoint in requests
        assert requests.count(endpoint)==1
        if any(r.reason=="ready" for r in failed):
            observed_failures.append("timeout_"+endpoint)
    return dict(positive_controls=2,rebind_challenges=total,invalid_screens=invalid,
                projection_challenges=len(foreign_fields)+1,macro_fields=len(macro),
                warning_challenges=5,synthetic_timeouts=4,unexpected=observed_failures,
                approval_granted=False,network_calls=0)
