"""Additional conserved PIP-81 trials. No real RPC, credentials or application session."""
from __future__ import annotations

import asyncio
from collections import Counter
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import contradictions as extra
from matrix import fx, expect, digest


def prepare_case(bridge, layout, prior, vector, problem, msg):
    r = fx.setup(bridge, layout, prior)
    existing = problem in {"existing_wrapped", "existing_wrapped_offset"}
    if existing:
        r.balances["tokens"][fx.f.WSOL] = fx.f.holding(fx.f.WSOL, 908)
        r.initial[3] = fx.f.token(fx.f.WSOL, 908)
        if bridge:
            r.after[3] = fx.f.token(fx.f.WSOL, 908)
            r.rent -= fx.f.RENT
    extra.matrix.alter(r, msg, prior, vector)
    names, _ = extra.assert_faithful(r, msg)
    if existing and not bridge:
        # The extra WSOL account is returned by both calls but never referenced by this message.
        expect(r.test_addresses[3] not in names, "direct wrapper unexpectedly present")
        r.after[3] = fx.f.token(fx.f.WSOL, 908)
    start, end = r.sim["preBalances"], r.sim["postBalances"]
    owned = [names.index(k) for k in r.test_addresses[1:] if k in names]
    expect(len(owned) == 2 + int(bridge), "unexpected owner keys")
    source, target = owned[:2]
    pool = names.index(next(iter(r.route.candidate_pools)))
    tracker = names.index(fx.tracker)
    expect(all(msg.is_maybe_writable(i) for i in [*owned, pool, tracker]), "non-writable slot")
    expect(start[source] > 1 and start[target] == 0, "account setup")
    original = start[0], end[0], start[tracker], end[tracker], sum(start), sum(end)
    if problem == "source_prior":
        start[source] += 1
        start[pool] -= 1
    elif problem == "source_to_absent_prior":
        start[source] -= 1
        start[target] += 1
    elif problem == "existing_wrapped_offset":
        expect(bridge and start[owned[2]] > 0, "existing wrapper required")
        start[owned[2]] += 1
        start[source] -= 1
    elif problem in {"excess_target", "split_amount", "split_new_accounts"}:
        # Both the account row and the corresponding vector are altered together.
        end[target] += 1
        r.after[2]["lamports"] += 1
        if problem == "excess_target":
            end[pool] -= 1
        else:
            sibling = 3 if problem == "split_new_accounts" else 1
            end[owned[sibling - 1]] -= 1
            r.after[sibling]["lamports"] -= 1
    else:
        expect(problem in {"control", "existing_wrapped"}, "unrecognized case")
    expect(original == (start[0], end[0], start[tracker], end[tracker], sum(start), sum(end)),
           "payer, tracker or total moved")
    expect(min(start + end) >= 0 and sum(start) - sum(end) == fx.f.FEE, "conservation")
    expect(all(msg.is_maybe_writable(i) or start[i] == end[i] for i in range(len(names))),
           "read-only change")
    mismatched = 0
    for k, n in enumerate(owned, 1):
        row = r.initial[k]
        mismatched += start[n] != (row["lamports"] if row else 0)
        expect(end[n] == r.after[k]["lamports"] > 0, "ending mismatch")
    expect(mismatched == {"source_prior": 1, "source_to_absent_prior": 2,
                          "existing_wrapped_offset": 2}.get(problem, 0), "wrong prior perturbation")
    actual = sum(end[n] - start[n] for n in owned)
    expect(actual - r.rent == {"source_prior": -1, "excess_target": 1}.get(problem, 0),
           "owner rent delta")
    return r


async def cases(version):
    extra.matrix.configure(version)
    seen, issues = [], []
    conditions, results = Counter(), Counter()
    for bridge in (False, True):
        for layout in ("none", "pool", "loaded", "split"):
            shape = "bridge" if bridge else "direct"
            ref = fx.setup(bridge, layout)
            msg = (await ref.prepare()).message
            fx.verify_reads(ref, False)
            problems = ["control", "existing_wrapped", "source_prior", "source_to_absent_prior",
                        "excess_target", "split_amount"]
            if bridge:
                problems += ["existing_wrapped_offset", "split_new_accounts"]
            for prior, vector, label in (("absent", "gain", "tracker increase"),
                                         ("present", "same", "tracker unchanged"),
                                         ("absent", "omit_loaded", "tracker increase")):
                for problem in problems:
                    r = prepare_case(bridge, layout, prior, vector, problem, msg)
                    try:
                        await r.prepare()
                    except fx.pf.PreflightError as exc:
                        actual = str(exc).removeprefix("Unexpected SOL movement (").removesuffix(")")
                    else:
                        raise AssertionError("unexpected acceptance")
                    fx.verify_reads(r, True)
                    faithful = problem in ("control", "existing_wrapped")
                    expected = label if version == "v3" or (version == "v4" and faithful) else "more"
                    if actual != expected:
                        issues.append([shape, layout, vector, problem, "unexpected description"])
                    results[actual if actual == expected else "unexpected"] += 1
                    conditions[problem] += 1
                    seen.append([shape, layout, vector, problem, digest(json.dumps(r.calls, sort_keys=True).encode())])
    expect(not fx.DENIED, "forbidden I/O")
    return dict(version=version, checker=digest(Path(__file__).read_bytes()),
                preflight=digest(Path(fx.pf.__file__).read_bytes()), accepted=0, refusals=len(seen),
                conditions=dict(conditions), results=dict(results), differences=issues, external_calls=0,
                calls_and_decisions=digest(json.dumps(seen).encode()))


if __name__ == "__main__":
    expect(sys.argv[1:] in (["v2"], ["v3"]), "v2 or v3 only")
    report = asyncio.run(cases(sys.argv[1]))
    print(json.dumps(report, indent=2, sort_keys=True))
    expect(not report["differences"], "unexpected responses")
