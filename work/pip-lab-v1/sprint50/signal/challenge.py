"""Isolated policy probes for one invented $8 market cut. Never starts an app."""
from __future__ import annotations

from copy import copy
from dataclasses import asdict
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace


HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
ISOLATED = LAB / "progress50/execution/round59/isolated.py"
STAGED = LAB / "live33/fixed/operator/trial04.json"
PINS = {
    HERE / "Plan.md": "beaba79cfe0bb8793cc62c80668acc7837eb3201a3dee26f30461a25b164afd5",
    ISOLATED: "ed03fedead3983ed68cf448a67391ceb758051d145fa5f0cb51d03a6a4c76b7e",
    STAGED: "7a44529f316da0eff425c6e18678a4247f873781fe2b56b9747586b1655cef7e",
}


def check(value, message):
    if not value:
        raise ValueError(message)


def digest(path):
    check(path.resolve() == path, "Unexpected source path")
    return sha256(path.read_bytes()).hexdigest()


def load():
    check(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
          and sys.dont_write_bytecode, "Use Python 3.12 -B -I -S")
    for path, expected in PINS.items():
        check(digest(path) == expected, "Changed pin " + path.name)
    # PIP-422 extracts only named voter, plan and tally definitions.
    # No app startup code, service imports, paths or account access.
    isolated = runpy.run_path(str(ISOLATED))
    version = json.loads(STAGED.read_bytes())
    for module, expected in isolated["PINS"].items():
        source = module + ".py"
        check(version[source] == expected == digest(STAGED.with_suffix("") / source),
              "Different staged definitions " + source)
    return isolated


W = "WHALE_TRACKER"
V = "VOLUME_ANALYST"
H = "DEV_WATCHER"
R = "RUG_GUARD"
M = "MACRO_CHIEF"
S = "SNIPER_EXEC"
G = "MIGRATION"
X = "X_SENTIMENT"
T = "TG_SCANNER"
E = "EXIT_MANAGER"
L = "LIQUIDITY_WARDEN"
P = "POSITION_SIZER"

# Expected NO roles after the fixed weak Whale vote, then expected ordinary
# tally, expected strength decision and a test-specific mutation.
CASES = [
    ("control", (), True, True, {}),
    ("second_optional", (V,), True, True, {"wash_pct": 26}),
    ("two_optionals_with_fault", (V,), False, False, {"wash_pct": 26, "fault": True}),
    ("holder_599", (H,), True, False, {"audit_first": 401}),
    ("price_599", (X, T), False, False, {"price_first": 401}),
    ("price_and_holder_599", (X, T, H), False, False, {"audit_first": 401, "price_first": 401}),
    ("earlier_holder_failed", (H,), True, False, {"prior_mint_disabled": False}),
    ("wrong_prior_pool", (H, X, T), False, False, {"prior_pair": "other"}),
    ("recent_closes_absent", (S,), True, False, {"closes": ()}),
    ("no_migration_evidence", (G,), True, False, {"migration_verified": None}),
    ("migration_refused", (G, M), False, False, {"migration_verified": False}),
    ("sale_at_age_120", (), True, True, {"sale_at": 880}),
    ("sale_at_age_121", (R,), False, False, {"sale_at": 879}),
    ("pool_too_young", (R,), False, False, {"age_minutes": 9}),
    ("macro_at_age_600", (), True, True, {"macro_at": 400}),
    ("macro_at_age_601", (M,), False, False, {"macro_at": 399}),
    ("entry_summary_missing", (L, S, E, M), False, False, {"quote_full": False}),
    ("issuer_flag", (H,), True, False, {"flagged": True}),
]


def context(lib, changes):
    env = lib["E"]
    ctx = lib["fixture"]()
    ctx.equity, ctx.cash, ctx.reference_only = 8., 7.40, False
    c = ctx.token
    # Synthetic, direct inputs to pure functions. No account or verified mark.
    c.price, c.closes, c.change_5m = 1., (.95, .98, 1.), 2.
    c.liquidity_usd, c.whale_net_usd = 51_000, 749
    c.entry_quote_raw, c.tokens_quote_raw, c.return_quote_raw = 600000, 595560, 591153
    c.quote_usdc_price, c.mint_decimals = 1., 6
    for key, val in changes.items():
        if key in vars(c):
            setattr(c, key, val)
        else:
            check(key in {"audit_first", "price_first", "prior_mint_disabled", "prior_pair",
                          "flagged", "fault"}, "Unknown test field " + key)
    book = dict(cash=ctx.cash, equity=ctx.equity, budget=10., risk_mode=env["BALANCE"],
                funded=True, capital=8., capital_exact="8.00", reference_only=False,
                sol_price=60., connected=False, armed=False, authorized=False)
    plan, ctx.limits = env["plan_and_limits"](c, book)
    check((plan.amount, plan.gas_usd) == (.60, .003), "Unexpected plan")
    check((ctx.limits.min_entry, ctx.limits.max_entry) == (Decimal(".40"), Decimal(".80")),
          "Unexpected limits")
    ctx.plan = SimpleNamespace(**asdict(plan))
    older, middle = copy(c), copy(c)
    older.price, middle.price = .95, .98
    older.pair = changes.get("prior_pair", c.pair)
    older.mint_disabled = changes.get("prior_mint_disabled", True)
    older.observed_at = changes.get("price_first", 400)
    older.audit_at = changes.get("audit_first", 400)
    middle.observed_at = middle.audit_at = 700
    point = env["point"]
    ctx.market = env["History"](point(c, 3, 1000), (point(older, 1, 401), point(middle, 2, 701)),
                                changes.get("flagged", False), True)
    return ctx


def evaluate(lib):
    env = lib["E"]
    check(env["VETOES"] == {R, M} and env["APPROVALS"] == 10 and
          env["REQUIRED"] == {R, M, H, S, G, L, E, P} and
          set(env["AGENTS"]) == env["REQUIRED"] | {W, V, X, T}, "Policy drift")
    rows = []
    for name, extra_no, base, final, changes in CASES:
        ctx = context(lib, changes)
        votes = [lib["vote"](ctx, agent) for agent in env["AGENTS"]]
        faults = ("synthetic evaluation fault",) if changes.get("fault") else ()
        decision = env["tally"](votes, faults)
        gate = lib["gate"](decision, ctx)
        no = {v["agent"]: v["reason"] for v in decision.votes if v["vote"] == "NO"}
        expected = {W, *extra_no}
        check(set(no) == expected and decision.yes == 12 - len(expected), (name, no))
        check(set(decision.vetoes) == expected.intersection({R, M}) and decision.faults == faults,
              (name, "wrong veto or fault"))
        check(decision.approved is base and gate is final, (name, decision.approved, gate))
        rows.append(dict(case=name, yes=decision.yes, no=no, vetoes=list(decision.vetoes),
                         faults=list(decision.faults), tally=decision.approved, strength=gate,
                         history_usable=env["usable"](ctx),
                         price_seconds=1000 - ctx.market.previous[0].observed_at,
                         holder_seconds=1000 - ctx.market.previous[0].audit_at))
    return rows


def main():
    lib = load()
    rows = evaluate(lib)
    tens = [row for row in rows if row["yes"] == 10]
    summary = dict(cases=len(rows), exact_ten=len(tens),
                   ten_pass_tally=sum(row["tally"] for row in tens),
                   ten_pass_strength=sum(row["strength"] for row in tens))
    record = dict(scope="Artificial 60-cent decision inputs only. No market evidence or authority.",
                  code_sha256=digest(Path(__file__).resolve()),
                  pins={str(k.relative_to(LAB).as_posix()): v for k, v in PINS.items()},
                  staged_definitions=lib["PINS"], assumptions=dict(equity=8, free=7.4,
                  plan_micro=600000, synthetic_sol_mark=60, per_side_micro=3000,
                  entry_min_raw=595560, reverse_min_micro=591153, after_network_micro=585153),
                  summary=summary, cases=rows)
    result = HERE / "Challenges.json"
    raw = (json.dumps(record, ensure_ascii=False, indent=2) + "\n").encode()
    if sys.argv[1:] == ["write"]:
        with result.open("xb") as f:
            f.write(raw)
    else:
        check(sys.argv[1:] in ([], ["verify"]), "Use write once or verify")
        check(raw == result.read_bytes(), "Lead challenge receipt differs")
    print(json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    main()
