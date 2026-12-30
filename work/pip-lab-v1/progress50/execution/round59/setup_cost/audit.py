"""PIP-422. Source-only policy checks. No application code is evaluated."""
import ast
import json
from hashlib import sha256
from itertools import islice
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / "steps/screen/strict"
PINS = {
    "core/models.py": "b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a",
    "core/voting_engine.py": "73ef1fc0ed406bc431dd96e211108bf8aa43f1e5782c311b58c007c7897e6470",
    "agents/trade.py": "c15791f391a7998c796821523f381e0201c3b1361f05963ed600a21131c3298e",
    "agents/strength.py": "47e51f3f76c1b10b28ac01be78a84bf2c99ee498df4fb03c94319d52c2a43036",
    "core/pipeline.py": "0f7c8f9d2bf3f9bc37c0ba3f0b6a4f797208dbccdcf432e1a5aadf6086ec8687",
    "live/admission.py": "c6e65e06425a792cb4315f7a3ccafe2fad88067b3f2ded445ea864de45ec59ea",
    "live/orders.py": "a781d80dbc0efa0f4142f6d40122e0651cf0c132935564b7feec4cde2ca6154b",  # 276–331
}


def source(name):
    with (ROOT / name).open("rb") as stream:
        data = b"".join(islice(stream, 275, 331)) if name == "live/orders.py" else stream.read()
    assert sha256(data).hexdigest() == PINS[name], name
    return data.decode("utf-8-sig")


def ordered(text, *parts):
    start = 0
    for part in parts:
        start = text.index(part, start) + len(part)


def check():
    models = source("core/models.py")
    ordered(models, 'AGENTS = tuple(ROLE_NAMES)', 'VETOES = frozenset({"RUG_GUARD", "MACRO_CHIEF"})',
            'APPROVALS = 10')
    roles = next(n.value for n in ast.parse(models).body if isinstance(n, ast.Assign)
                 and ast.unparse(n.targets[0]) == "ROLE_NAMES")
    assert len(set(ast.literal_eval(roles))) == 12
    ordered(source("core/voting_engine.py"), 'a in VETOES and seen[a]["vote"] != "YES"',
            'yes >= APPROVALS and not vetoes and not errors', 'qualified(d) and usable(ctx)',
            'and not ctx.reference_only')
    declines = sorted(n.value.args[0].value for gate in ast.walk(ast.parse(source("agents/trade.py")))
                      if isinstance(gate, ast.If) and ast.unparse(gate.test) == "ctx.reference_only"
                      for n in gate.body if isinstance(n, ast.Return)
                      and ast.unparse(n.value.func) == "vote" and n.value.args[1].value is False)
    assert declines == ["EXIT_MANAGER", "POSITION_SIZER", "SNIPER_EXEC"]
    strength = source("agents/strength.py")
    required = next(n.value.args[0] for n in ast.parse(strength).body if isinstance(n, ast.Assign)
                    and ast.unparse(n.targets[0]) == "REQUIRED")
    assert len(ast.literal_eval(required)) == 8 and 'REQUIRED <= {' in strength
    ordered(source("core/pipeline.py"), "qualified(decision) and market_session(current)",
            'elif decision.approved and self.watching:', 'entered = False',
            '"Awaiting wallet checks" if current.get("armed") else "Watch only, wallet not armed"')

    admission = source("live/admission.py")
    ordered(admission, 'TTL = 30', 'live_count(status.get("workers"), now) == 12',
            'async def entry_for(', 'check_scanner(state, now, entry=True', 'wallet.get("armed") is True',
            '_profile(wallet) == limits', 'len(rows) == len(tokens) == 1', 'target = MARKET if market else ORIGINAL',
            'wallet.get("authorized") is True', 'wallet.get("funded") is True', 'scan.get("reference_only") is False',
            'fingerprint(data) == scan.get("evidence_hash")', 'fresh(scan["at"], now, TTL)',
            'scan["approved"] is True and scan["entered"] is False and scan["faults"] == []',
            'scan["vetoes"] == [] and scan["action"] == "Awaiting wallet checks"',
            'decision = tally(scan["votes"])', 'require(decision.approved', 'if market:',
            'require(qualified(decision)', 'window = verify_history(', 'await VotingEngine().evaluate(c, view',
            'require(verified.approved', 'plan.amount == scan["amount"]', 'all(x["vote"] == y["vote"]',
            'estimated_round_trip_ok(plan,', 'estimated_round_trip_ok(replace(plan, amount=float(principal))',
            'book.can_enter(mint, debit / MICRO, now) and not book.exits(now)', 'return Intent(')
    ordered(admission, 'def check_debit(', '0 < fee <= FEE_CAP and 0 <= rent <= RENT_CAP', 'if order.buy:',
            'require(count <= 3', 'GAS_RESERVE + 3 * FEE_CAP * count', 'type(reverse_minimum) is int',
            'cost <= min(limits.max_entry, equity / 10)', 'proceeds - (fee + FEE_CAP) * unit_fee >= debit * D(".95")',
            'net_exit > cost * D(".85")', 'equity - cost + net_exit >= limits.floor')
    submit = source("live/orders.py")
    ordered(submit, 'checked.order == order', '_program_binding(', 'num_required_signatures == 1',
            'check_debit(', 'reverse_minimum=checked.reverse_minimum', 'fresh(checked.started, now, 20)',
            'fresh(checked.reference_at, now, 30)', 'all(fresh(stamp, now, limit)', 'verify_debit()',
            'p.last_height - 180 <= height <= p.last_height - 12', 'ages = await recheck(order)',
            '_check_halt(book, order) == halted', 'verify_debit()', 'verify_times(ages, "at signing")',
            'VersionedTransaction(p.message, [signer])', 'journal.reserve(', 'ages = await recheck(order)',
            '_check_halt(book, order) == halted', 'verify_debit()', 'journal.pending.get("signature") == signature',
            'verify_times(ages, "before broadcast")', 'await _broadcast(')
    return {
        "ballot": {"roles": 12, "minimum_yes": 10, "vetoes": ["RUG_GUARD", "MACRO_CHIEF"],
                   "faults_allowed": 0, "reference_no": declines, "reference_yes_ceiling": 12 - len(declines),
                   "market_required_subset_size": 8},
        "scanner": "An armed watch approval awaits checks with entered=False.",
        "admission": "Fresh matched evidence, profile and roster, retally, repeat vote and size, two estimated recovery checks and account limits. Market also requires active funding and history verification.",
        "buy_debit": "Reverse minimum, fee and rent limits, exit reserve, size cap, recovery >=95% of debit after network fees, net exit >85% of cost and equity floor.",
        "submit": "Recheck, halt, same prepared debit and freshness before signing and again after reservation before broadcast. Swap age 20s, independent price age 30s.",
        "scope": "Static policy only. Callback implementation and actual outcomes unverified.",
    }


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
