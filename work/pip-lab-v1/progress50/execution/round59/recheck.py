"""PIP-422. Read-only verification with isolated synthetic voters only."""
from collections import Counter
from dataclasses import replace
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
LAB = runpy.run_path(str(HERE / "isolated.py"))
E, vote, fixture, planned = (LAB[k] for k in ("E", "vote", "fixture", "planned"))
M, R, L, S, X, P = "MACRO_CHIEF", "RUG_GUARD", "LIQUIDITY_WARDEN", "SNIPER_EXEC", "EXIT_MANAGER", "POSITION_SIZER"


def audit(name):
    return runpy.run_path(str(HERE / name / "audit.py"))


def profiles():
    """Run every voter on each independent snapshot. No quote is generated."""
    samples = {}
    def row(name, expected_no, *, watch=False, gas_mark=20, **token):
        ctx = planned(reference=watch, market=not watch, gas_mark=gas_mark)
        assert ctx.plan.amount == .50
        if not watch and gas_mark == 20:
            assert ctx.plan.gas_usd == .001
            ctx.token.return_quote_raw = 486374
        else:
            assert ctx.plan.gas_usd == .02
        for key, value in token.items():
            setattr(ctx.token, key, value)
        ballots = [vote(ctx, k) for k in E["AGENTS"]]
        decision = E["tally"](ballots)
        no = [v["agent"] for v in ballots if v["vote"] == "NO"]
        assert not decision.faults and set(no) == set(expected_no), (name, no)
        assert decision.yes == 12 - len(no)
        ok = LAB["gate"](decision, ctx)
        assert ok == (name in {"invented_market_control", "ten_optional_missing", "impact_at_cap"})
        samples[name] = dict(yes=decision.yes, no=no, vetoes=list(decision.vetoes),
                             tally_gate=decision.approved, after_roster_gate=ok)
        return ctx, decision

    row("reference_535000", [P,S,X], watch=True)
    row("reference_515000", [P,S,X], watch=True, return_quote_raw=515000)
    row("reference_514999", [P,S,X,M], watch=True, return_quote_raw=514999)
    row("reference_missing", [P,S,X,M,L], watch=True, quote_full=False)
    market, decision = row("invented_market_control", [])
    row("impact_at_cap", [], impact_pct=1)
    row("ten_optional_missing", ["WHALE_TRACKER", "VOLUME_ANALYST"], whale_net_usd=0, volume_5m=1000)
    row("ten_required_missing", ["WHALE_TRACKER", "MIGRATION"], whale_net_usd=0, migration_verified=None)
    for name, overrides in (("omitted_pair", dict(quote_full=False)),
                            ("bad_amount", dict(entry_quote_raw=500001)),
                            ("expired_buy", dict(quote_at=939, exit_quote_at=945)),
                            ("no_return", dict(return_quote_raw=None)),
                            ("late_sale_request", dict(quote_at=980, exit_quote_at=993)),
                            ("impact_above_cap", dict(impact_pct=1.000001))):
        row(name, [L,M,S,X], **overrides)
    row("one_unit_short", [M,S,X], return_quote_raw=476999)
    row("prior_sale_missing", [R], sale_at=None)
    row("migration_omitted", ["MIGRATION"], migration_verified=None)
    row("migration_failed", ["MIGRATION",M], migration_verified=False)
    row("market_adverse", [M], btc_change_pct=-6)
    row("separate_exit_estimate", [X], gas_mark=400)
    assert E["qualified"](decision)
    market.market = replace(market.market, flagged=True)
    assert not LAB["gate"](decision, market)
    market.market = replace(market.market, flagged=False, verified=False)
    assert not LAB["gate"](decision, market)
    assert len(samples) == 20
    return samples


def first_failure():
    """Mask many failures with an earlier NO, then reveal one gate at a time."""
    ctx = fixture()
    t, plan = ctx.token, ctx.plan
    stages = [
        (ctx,"halted",True,"Equity circuit"),
        (t,"macro_at",None,"BTC/SOL trend"),
        (t,"btc_change_pct",-6,"24h BTC"),
        (t,"migration_verified",False,"Migration check failed"),
        (ctx,"stale",True,"Portfolio marks"),
        (ctx,"cash",.49,"Order outside"),
        (t,"quote_full",False,"Missing full"),
        (t,"quote_pool","other","Token or pool"),
        (t,"quote_at",939,"Entry quote"),
        (t,"exit_quote_at",1001,"Exit quote"),
        (t,"tokens_quote_raw",None,"Missing quantity"),
        (t,"entry_quote_raw",500001,"Quoted size"),
        (t,"impact_pct",1.1,"Impact"),
        (plan,"gas_usd",None,"Unknown network fee"),
        (t,"return_quote_raw",514999,"Entry and immediate"),
    ]
    original = [getattr(obj, key) for obj,key,_,_ in stages]
    for obj, key, bad, _ in stages:
        setattr(obj, key, bad)
    order = []
    for (obj, key, _, reason), prior in zip(stages, original, strict=True):
        v = vote(ctx)
        assert v["vote"] == "NO" and v["reason"].startswith(reason), key
        order.append(key)
        setattr(obj, key, prior)
    assert vote(ctx)["vote"] == "YES"
    return order


def policy(expected):
    # Exhaustive role combinations, not a market probability or scanner replay.
    all_roles = E["AGENTS"]
    assert tuple(E["VOTERS"]) == all_roles and set(all_roles) >= E["REQUIRED"] >= E["VETOES"]
    matrix = []
    totals = Counter()
    for n in range(13):
        counts = Counter()
        for chosen in combinations(all_roles, n):
            yes = set(chosen)
            d = E["tally"]([E["vote"](k, k in yes, 50, "synthetic") for k in all_roles])
            assert d.yes == n and not d.faults
            assert d.approved == (n >= 10 and E["VETOES"] <= yes)
            assert E["qualified"](d) == (n >= 10 and E["REQUIRED"] <= yes)
            counts["allocations"] += 1
            counts["missing_veto"] += bool(d.vetoes)
            counts["both_vetoes_but_missing_required"] += not d.vetoes and not E["REQUIRED"] <= yes
            counts["all_required_below_quorum"] += n < 10 and E["REQUIRED"] <= yes
            counts["all_required_and_quorum"] += E["qualified"](d)
            totals["patterns"] += 1
            totals["ten_plus"] += n >= 10
            totals["tally"] += d.approved
            totals["qualified"] += E["qualified"](d)
        if n >= 9:
            matrix.append(dict(yes=n, **counts))
    assert matrix == expected["matrix"]
    assert totals == dict(patterns=4096, ten_plus=79, tally=56, qualified=11)
    votes = [E["vote"](k, True, 50, "synthetic") for k in all_roles]
    for malformed in (votes[:-1], votes + [votes[0]], votes[1:] + [dict(votes[0], reason=True)]):
        d = E["tally"](malformed)
        assert not d.approved and d.faults and not E["qualified"](d)
    return dict(**totals, breakdown=matrix, invalid_controls=3, required=sorted(E["REQUIRED"]))


def verify():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    sources = {k:audit(k)["check"]() for k in ("quote_guard", "repeat_asset", "setup_cost", "lot_floor")}
    path = sources["repeat_asset"]
    assert path["quotes_before_ballots"] and path["macro_yes_requires_route_check"]
    assert not path["prior_macro_yes_required"]
    roles = sources["quote_guard"]
    assert roles["direct_quote_problem"] == [L] and set(roles["via_route_risk"]) == {S,X,M}
    assert roles["without_paired_quote"] == 8 and set(roles["matrix"]) == set(E["AGENTS"])
    assert sources["setup_cost"]["ballot"]["reference_yes_ceiling"] == 9
    workers = {n:audit(n)["check"](fixture, vote) for n in
               ("cash_cap", "fee_room", "exact_units", "stop_gap", "critic")}
    checks = {n:next(v[k] for k in ("cases", "checks", "tests") if k in v) for n,v in workers.items()}
    assert sum(checks.values()) == 361
    assert workers["fee_room"]["min_back_at_2c"]["par"] == 515000
    assert workers["exact_units"]["different_lot_same_ballot"] == 5
    assert workers["critic"]["missing_quote_yes"] == 0
    scope = runpy.run_path(str(HERE/"precision.py"))["check"](LAB, audit("critic"))
    owners = json.loads((HERE/"Contributions.json").read_bytes())
    assert set(owners) == {"execution", *sources, *workers}
    digest = sha256()
    for f in sorted([HERE/"Contract.md", HERE/"Contributions.json", *HERE.glob("*.py"),
                     *HERE.glob("*/*.py")]):
        digest.update(f.relative_to(HERE).as_posix().encode() + b"\0" + sha256(f.read_bytes()).digest())
    return dict(task="PIP-422", code_and_owners_sha256=digest.hexdigest(), owners=len(owners),
                quote_problem=roles["direct_quote_problem"], route_risk=roles["via_route_risk"],
                upstream_quote_needs_macro_yes=path["prior_macro_yes_required"], dependencies=roles["matrix"],
                synthetic=profiles(), macro_first_failures=first_failure(), role_combinations=policy(sources["lot_floor"]),
                probe_cases=checks, cost_tests=workers["fee_room"]["macro_then_warden"],
                isolated_precision=scope, observed_votes=0, new_quotes=0, verified_trades=0, live_authority=False,
                policy_changes=0, official_credit=0)


def render():
    return (json.dumps(verify(), sort_keys=True, indent=2, allow_nan=False) + "\n").encode("ascii")


if __name__ == "__main__":
    if render() != (HERE/"Results.json").read_bytes():
        raise SystemExit("Report mismatch")
    print("PIP-422 verified. 20 synthetic snapshots, 4096 ballot patterns, 0 observations or trades.")
