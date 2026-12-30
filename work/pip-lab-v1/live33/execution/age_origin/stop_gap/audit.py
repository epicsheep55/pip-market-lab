"""PIP-461. Public request, proof, scan and monitor clocks. No app imports or clock reads."""
from __future__ import annotations
import ast
from decimal import Decimal
from hashlib import sha256
import json
import math
from pathlib import Path
from types import SimpleNamespace as NS


HERE = Path(__file__).resolve().parent
LAB = HERE.parents[3]
ARCHIVE = LAB / "progress50/steps/screen/before"
PINS = {
    "agents/common": "5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1",
    "agents/proof": "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
    "core/evidence_status": "db314b9686e4c05e6cbe414a47c8ba3bcc56d0919264c02697d531d071f77ad9",
    "data/entry_quotes": "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
    "data/market_checks": "65acf1deecaf8cc8637b98f82b8e4b1c2150732d63e27a878492b63b82094f24",
}


def source(module):
    root = LAB / "live33/execution/next" if module == "data/market_checks" else ARCHIVE
    data = (root / (module + ".py")).read_bytes()
    assert sha256(data).hexdigest() == PINS[module], module
    return data.decode("utf-8-sig")


def readers():
    raw = (HERE / "Extract.json").read_bytes()
    assert sha256(raw).hexdigest() == "7424a4623879db3106f36480dffdd67a02830360e56500754ca73bffbbbbd869"
    frozen = json.loads(raw)
    env = dict(math=math, Decimal=Decimal)
    for module, names in (
        ("agents/common", {"number", "fresh"}),
        ("agents/proof", {"count", "quote_problem"}),
        ("core/quote_monitor", {"_time", "summarize_quotes", "validated_monitor"}),
        ("core/health", {"_quote_state"}),
    ):
        text = ("\n".join(frozen[module]["functions"].values()) if module in frozen else source(module))
        tree = ast.parse(text)
        if module == "agents/proof":
            ttl, = [a.value.value for a in tree.body if isinstance(a, ast.Assign)
                    and a.targets[0].id == "QUOTE_TTL"]
            assert ttl == 60
            env["QUOTE_TTL"] = ttl
        nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
        assert len(nodes) == len(names)
        exec(compile(ast.Module(nodes, []), module, "exec"), env)
    pipe = frozen["core/pipeline"]["timing"]
    assert pipe["798"] == "at = clock()" and "describe(token, plan, at)" in pipe["839"]
    assert 'token.quote_at' in pipe["868"] and 'token.exit_quote_at' in pipe["868"]
    assert 'at=clock()' in pipe["920"] and 'summarize_quotes(self.status)' in pipe["926"]
    assert '"checked_at": int(now)' in frozen["core/health"]["timing"]["125"]
    return env


def report(begin, end, at):
    return dict(cycle=1, source="live", at=at, quote_at=begin, exit_quote_at=end,
                quote_coverage=True, quote_status="Two-way quote checked")


def summary(env, at, *rows):
    status = dict(cycle=1, mode="live", paper=False, at=at, scans=list(rows))
    status["quote_monitor"] = env["summarize_quotes"](status)
    return status


def check():
    entry = source("data/entry_quotes")
    pos = [entry.index(s) for s in ("at = time.time()", "data = await _request(client,",
           "return at, minimum, impact", "if not at <= back_at <= now <= at + 12:",
           "quote_at=at, exit_quote_at=back_at")]
    assert pos == sorted(pos) and entry.count("return at, minimum, impact") == 2
    assert entry.count("ttl=8, auth=None") == 2
    describe = source("core/evidence_status")
    assert "route = quote_problem(c, p, now)" in describe
    assert '"quote_coverage": not route, "quote_status": route or "Two-way quote checked"' in describe
    env = readers()
    t = 1_700_000_000.875

    def proof(begin, end, now):
        c = NS(mint="A", pair="P", quote_mint_in_scope="A", quote_pool="P",
               quote_status="verified", quote_full=True, quote_at=begin, exit_quote_at=end,
               entry_quote_raw=500000, tokens_quote_raw=1, return_quote_raw=1,
               impact_pct=0, quote_usdc_price=None)
        return env["quote_problem"](c, NS(amount=.50), now)

    def state(status, now):
        return env["_quote_state"](status, now, True, True, True, False)

    tick = math.ulp(t)
    assert not proof(t, t, t) and not proof(t, t + 12, t + 60)
    assert proof(t, t + 12 + tick, t + 13) == "Entry and exit quotes do not belong to one check"
    assert proof(t, t + 2.1, t + 2) == "Exit quote expired or missing"
    assert proof(t, t + 2.1, t + 60 + tick) == "Entry quote expired or missing"
    tree = ast.parse(source("data/market_checks"))
    guard, = [n.test for n in ast.walk(tree) if isinstance(n, ast.If) and n.lineno == 93]
    date = int(t) - 7
    assert not eval(compile(ast.Expression(guard), "<EOF>", "eval"),
                    dict(date_age=t-date, age=7, elapsed_ns=125_000_000, ttl=8))
    assert not proof(t, t + 2.1, t + 60)
    first = report(t, t + 2.1, t + 4)
    status = summary(env, t + 10, first)
    deadline = status["quote_monitor"]["fresh_until"]
    assert deadline == t + 60 and deadline - date == 67.875
    assert state(status, deadline) == "recent"
    assert state(status, deadline + tick) == "expired"
    assert int(deadline + tick) == int(deadline)
    late = summary(env, t + 61, first)
    assert late["quote_monitor"]["complete"] == 1 and state(late, t + 61) == "expired"
    both = summary(env, t + 20, first, report(t + 9, t + 12, t + 13))
    assert both["quote_monitor"]["fresh_until"] == t + 69 and state(both, t + 61) == "recent"
    status["quote_monitor"]["fresh_until"] = t + 70
    assert state(status, deadline) == "invalid"
    for buy, sale in ((t, t + 2.1 - 5), (t - 7.875, t + 4.25)):
        assert proof(buy, sale, t + 8) == "Entry and exit quotes do not belong to one check"
        assert not summary(env, t + 9, report(buy, sale, t + 8))["quote_monitor"]
    return dict(pair_limit_s=12, proof_limit_s=60, monitor_origin="latest covered buy dispatch",
                epoch_spacing_s=tick, message_age_at_deadline_s=deadline-date,
                later_publication_extends_expiry=False, backdating_conflicts=2,
                provider_market_time_known=False, synthetic_only=True)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
