"""Isolated presentation checks on invented inputs. No application imports or state."""
import ast
from decimal import Decimal, localcontext
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3] / "steps/screen/strict"
PINS = {
    "core/evidence_status.py": "db314b9686e4c05e6cbe414a47c8ba3bcc56d0919264c02697d531d071f77ad9",
    "agents/common.py": "5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1",
    "agents/proof.py": "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
    "core/models.py": "b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a",
    "agents/risk.py": "71896e665a3c56ad2041e4660cf2f9c9a3b78d2a449cd0d8f53035d0b15d7dee",
    "data/entry_quotes.py": "b9b7930a2aa183ee7655d90adf9adc81f5956e943dd484919183fa188eeaf496",
    "core/pipeline.py": "0f7c8f9d2bf3f9bc37c0ba3f0b6a4f797208dbccdcf432e1a5aadf6086ec8687",
    "dashboard/web/app.js": "2c3a426b25c60bef87ed2ea158f7db88dfb07119bd2919e1e63471c81395cc67",
}


def source(path):
    raw = (ROOT / path).read_bytes()
    assert sha256(raw).hexdigest() == PINS[path], path
    return raw.decode("utf-8")


def check():
    parts = []
    for path, wanted in (
        ("agents/common.py", "number fresh"),
        ("agents/proof.py", "count dev_complete social_complete migration_problem volume_complete "
                            "quote_problem impact_text quoted_costs route_risk"),
        ("core/evidence_status.py", "describe source_summary"),
    ):
        module = ast.parse(source(path))
        chosen = [n for n in module.body if type(n) is ast.FunctionDef and n.name in wanted.split()]
        assert {n.name for n in chosen} == set(wanted.split())
        assert all(not n.decorator_list for n in chosen)
        parts.extend(chosen)
    assert "MAX_SLIPPAGE_PCT = 1.0" in source("core/models.py")
    assert "QUOTE_TTL = 60" in source("agents/proof.py")
    assert "if issue := route_risk(c, ctx.plan, ctx.now)" in source("agents/risk.py")
    assert "**describe(token, plan, at)" in source("core/pipeline.py")
    entry = source("data/entry_quotes.py")
    assert 'on entry · exit quote skipped' in entry and "impact_pct=max(impact, reverse_impact)" in entry
    clear = next(n for n in ast.parse(entry).body if getattr(n, "name", None) == "clear_quote")
    assert "quote_status=reason" in ast.unparse(clear) and "quote_check=" not in ast.unparse(clear)
    web = source("dashboard/web/app.js")
    assert "['Jupiter quote',s.quote_check" in web and "row[src.key+'_status']" in web
    assert "esc(vote.reason)" in web and "s.reference_only!==false" in web.split("function quotePreview(")[1][:400]
    env = dict(Decimal=Decimal, localcontext=localcontext, MAX_SLIPPAGE_PCT=1.0,
               MAX_AGE=120, QUOTE_TTL=60, MIGRATION_TTL=90, Candidate=SimpleNamespace, Plan=SimpleNamespace)
    exec(compile(ast.Module(parts, []), "<pure status helpers>", "exec"), env)
    plan = SimpleNamespace(amount=.50, gas_usd=.02)
    sample = dict(source="live", quote_check="Jupiter USD 0.25", quote_full=True, quote_status="verified",
                  mint="token", pair="pool", quote_pool="pool", quote_mint_in_scope="token",
                  quote_at=990, exit_quote_at=998, entry_quote_raw=500000, tokens_quote_raw=100,
                  return_quote_raw=515000, quote_usdc_price=None, impact_pct=1.0,
                  creator="", migration_verified=None, migration_status="", x_mentions=None,
                  x_independent=None, tg_mentions=None, tg_independent=None, observed_at=None,
                  dev_status="", dev_rugs=None, dev_dumps=None, dev_at=None, volume_status="",
                  volume_median_5m=None, x_status="fixture", tg_status="fixture", x_link="", tg_link="",
                  tg_members=None, tg_public_status="", notes=())

    def examine(p=plan, **changes):
        candidate = SimpleNamespace(**(sample | changes))
        status = env["describe"](candidate, p, 1000)
        return status, env["route_risk"](candidate, p, 1000)

    below, below_issue = examine(impact_pct=.999)
    exact, exact_issue = examine()
    over, over_issue = examine(impact_pct=1.000001)
    cost, cost_issue = examine(return_quote_raw=514999)
    cheaper, cheaper_issue = examine(SimpleNamespace(amount=.50, gas_usd=.019), return_quote_raw=514999)
    skipped_reason = env["impact_text"](1.000001) + " on entry · exit quote skipped"
    skipped, skipped_issue = examine(quote_full=False, quote_status=skipped_reason, impact_pct=None,
                                   entry_quote_raw=None, tokens_quote_raw=None, return_quote_raw=None,
                                   quote_pool="", quote_mint_in_scope="", quote_at=None, exit_quote_at=None)
    assert not any((below_issue, exact_issue, cheaper_issue))
    assert "0.999%" in below["quote_check"] and "1.000%" in exact["quote_check"]
    assert "Highest impact above 1%" in over["quote_check"] and "1.000001%" in over_issue
    assert cost == cheaper and cost_issue == "Entry and immediate exit could cost over 5% before rent"
    assert "0.514999 USDC min, before network costs" in cost["quote_check"]
    complete = [below, exact, over, cost, cheaper]
    assert all(s["quote_coverage"] and s["quote_status"] == "Two-way quote checked" for s in complete)
    assert not skipped["quote_coverage"] and skipped["quote_status"] == skipped_issue == skipped_reason
    assert skipped["quote_check"] == sample["quote_check"]
    summary = env["source_summary"](complete)["Entry/exit"]
    assert summary == "5/5 complete"
    return dict(synthetic_cases=6, complete_summary=summary, impact_at_cap=exact["quote_check"],
                impact_over_cap=over["quote_check"], skipped_status=skipped["quote_status"],
                skipped_quote_field=skipped["quote_check"], cost_status=cost["quote_status"],
                cost_detail=cost["quote_check"], separate_cost_reason=cost_issue,
                gas_micro_usd_each_pass=19000, gas_micro_usd_each_block=20000,
                same_description_despite_different_cost_outcomes=True,
                interpretation="Coverage measures quote completeness. Entry skips have a status. "
                "Full quotes flag excess impact. The quote detail alone omits the after-cost decision. "
                "A separate Risk Gate reason can explain that decision when reached.")


if __name__ == "__main__":
    print(json.dumps(check(), ensure_ascii=True, sort_keys=True))
