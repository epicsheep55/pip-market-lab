"""PIP-381. Verify the static reason path without importing or running the app."""
import ast
import json
from pathlib import Path


def check():
    assert __debug__
    root = Path(__file__).resolve().parents[3] / "steps/screen/strict"

    def source(name):
        return (root / name).read_text(encoding="utf-8")

    def ordered(contents, *fragments):
        pos = 0
        for part in fragments:
            pos = contents.index(part, pos) + len(part)

    def literal_map(name, variable):
        tree = ast.parse(source(name))
        node, = [n for n in tree.body if isinstance(n, ast.Assign)
                 and any(isinstance(t, ast.Name) and t.id == variable for t in n.targets)]
        return ast.literal_eval(node.value)

    cost = "Entry and immediate exit could cost over 5% before rent"
    missing = "Unknown network fee"
    proof = source("agents/proof.py")
    ordered(proof, 'def quote_problem(', 'c.quote_full is not True or c.quote_status != "verified"',
            'def quoted_costs(', 'debit = Decimal(c.entry_quote_raw) * max(par, rate)',
            'proceeds = Decimal(c.return_quote_raw) * min(par, rate)',
            'fees = 2 * Decimal(str(p.gas_usd)) * 1_000_000', 'return debit, proceeds - fees, fees',
            'def route_risk(', 'Minimum outputs already include DEX charges.',
            'issue = quote_problem(c, p, now)', 'return issue',
            'if c.impact_pct > MAX_SLIPPAGE_PCT:', 'return impact_text(c.impact_pct)',
            'if not number(p.gas_usd, 0, .10):', f'return "{missing}"',
            'debit, net, _ = quoted_costs(c, p)', 'if net < debit * Decimal(".95"):',
            f'return "{cost}"')
    ordered(source("agents/common.py"), 'type(x) in (int, float) and low <= x <= high',
            'def vote(', '"vote": "YES" if passed else "NO"', '"reason": reason')
    ordered(source("agents/risk.py"), 'async def macro_chief(',
            'if issue := route_risk(c, ctx.plan, ctx.now):',
            'return vote("MACRO_CHIEF", False, 100, issue)')
    assert literal_map("core/models.py", "ROLE_NAMES")["MACRO_CHIEF"] == "Risk Gate"
    assert "MACRO_CHIEF" not in literal_map("agents/strength.py", "NAMES")
    assert 'VETOES = frozenset({"RUG_GUARD", "MACRO_CHIEF"})' in source("core/models.py")
    ordered(source("core/evidence_status.py"), 'route = quote_problem(c, p, now)', 'if not route:',
            'USDC min, before network costs', 'Highest impact',
            '"quote_coverage": not route, "quote_status": route or "Two-way quote checked"',
            '"quote_check": quote')
    ordered(source("dashboard/health.py"), '"quote": "Entry/exit"',
            'def diagnostic(', 'source_summary(text, label, limit=512)',
            'elif decision.vetoes:', 'result["reason"] = "Veto"')
    ordered(source("dashboard/cli_monitor.py"), 'real = status.get("paper") is False',
            'if extra and real and context.get("quote_check"):', '" Quote check   "',
            'name in VETOES and vote == "NO"', 'label, color = "VETO", NEG',
            'diagnostic(item.get("reason"), name)', 'if label == "VETO" and extra and cols > 70:',
            'nameplate = name if legacy else labels[name]')
    ordered(source("dashboard/report.py"), 'def _cell(', 'label = "NO · VETO"',
            '<details class="ballot">', 'diagnostic(row.get("reason"), agent)',
            'def _vote_table(', 'if real:', 'context.get("quote_check")',
            'state = "Available" if available else "Incomplete"', 'Market votes',
            'real = status.get("paper") is False')
    return {
        "agent": "MACRO_CHIEF", "current_label": "Risk Gate", "vote": "NO",
        "cost_reason": cost, "unusable_fee_reason": missing,
        "route_check_order": ["quote validity", "impact", "network fee validity", "cost before rent"],
        "quote_coverage": "Entry/exit · Available · Two-way quote checked",
        "quote_detail": "USDC min, before network costs",
        "cli": "VETO with reason. Quote check needs a non-paper view and spare space.",
        "report": "NO · VETO with expandable reason. Market votes may separately say Veto.",
        "charges": "Minimum already includes DEX charges. Apply the planned network cost once per leg. Rent is excluded.",
        "interpretation": "Coverage can coexist with a veto. An unknown fee blocks comparison. Neither message establishes payment.",
    }


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True, ensure_ascii=True))
