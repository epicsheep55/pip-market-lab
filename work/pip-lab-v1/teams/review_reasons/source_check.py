"""Check source anchors without importing or executing any application code."""
import ast
from hashlib import sha256
import json
from pathlib import Path


root = Path(__file__).resolve().parents[4] / "outputs" / "crypto_consensus"
anchors = {
    "core/models": ["APPROVALS = 10", "MAX_AGE = 120"],
    "core/voting_engine": ["yes >= APPROVALS and not vetoes and not errors",
                           "qualified(d) and usable(ctx)"],
    "agents/strength": ['MARKET = "strength-pool-v1"', "stamp - min(by) < 600",
                        'REQUIRED <= {v["agent"]'],
    "agents/common": ["0 <= now - stamp <= limit"],
    "agents/proof": ["QUOTE_TTL = 60", "MIGRATION_TTL = 90", "0 <= c.exit_quote_at - c.quote_at <= 12"],
    "core/market_history": ["SPAN = 3600", "digest(result) == scan"],
    "core/pipeline": ['previous_totals.get(key, 0)', 'self.totals["approved"] +=',
                      'Voter pool recovering, entry blocked', 'Awaiting wallet checks'],
    "core/health": ["_fresh(status.get(\"at\"), now, 120)", "qualified(d) and not errors"],
    "core/workers": ["MAX_SILENCE = 8.0", '-5 <= now - row["heartbeat"] <= MAX_SILENCE'],
    "core/limits": ['capital * Decimal(".05")', 'capital * Decimal(".10")', 'return Limits(BALANCE, Decimal(0)'],
    "dashboard/health": ["MARKET_THRESHOLD = APPROVALS - len(WALLET_CHECKS)", "Required market check failed"],
    "dashboard/approval_archive": ['references.count(link) == 1', 'row["at"] + 120'],
    "dashboard/execution_notes": ["_DAY = 86_400", "key in output", "now - _DAY < at <= now"],
    "live/admission": ["TTL = 30", 'scan["market_at"] >= enabled_at', 'scan["action"] == "Awaiting wallet checks"',
                       "qualified(decision)", "verify_history(", "await VotingEngine().evaluate(",
                       "book.can_enter(", "not book.exits(now)", '>= debit * D(".95")', 'net_exit > cost * D(".85")'],
    "live/preflight": ["FEE_CAP = 50_000", "RENT_CAP = 5_000_000", "GAS_RESERVE = 1_000_000"],
    "live/routes": ['Decimal(impact).copy_abs() <= Decimal("0.01")'],
    "live/exchange": ["SLIPPAGE = 75", "route.candidate_pools == {order.audited_pool}",
                      "reverse.candidate_pools == {order.audited_pool}", "fresh(started, time.time(), 20)"],
    "live/session": ['batch == self.last_scan', 'self.last_scan = batch', 'status["at"] < self.enabled_at',
                     'key=lambda r: -r["yes"]', 'return await entry_for('],
    "live/orders": ['fresh(checked.started, now, 20)', 'verify_times(ages, "at signing")',
                    'journal.reserve(', 'verify_times(ages, "before broadcast")', 'await _broadcast('],
    "live/book": ["DAY, COOLDOWN, MAX_OPEN = 86_400, 300, 3", 's["cooldown"][mint] = now + COOLDOWN',
                  'del s["history"][:-256]'],
}
report = {"scope": "Static source strings in order and literal voter sets only.", "files": {}}
sets = {}
for name, parts in anchors.items():
    raw = (root / (name + ".py")).read_bytes()
    source = raw.decode("utf-8-sig")
    for item in ast.parse(source).body:
        if isinstance(item, ast.Assign) and isinstance(item.targets[0], ast.Name):
            key = item.targets[0].id
            if key in {"REQUIRED", "VETOES", "ROLE_NAMES"}:
                value = item.value if key == "ROLE_NAMES" else item.value.args[0]
                sets[key] = set(ast.literal_eval(value))
    start, lines = 0, []
    for part in parts:
        at = source.index(part, start)
        lines.append(1 + source.count("\n", 0, at))
        start = at + len(part)
    report["files"][name + ".py"] = {"sha256": sha256(raw).hexdigest(), "lines": lines}

if (sets["VETOES"] != {"RUG_GUARD", "MACRO_CHIEF"}
        or sets["REQUIRED"] != sets["VETOES"] | {"MIGRATION", "LIQUIDITY_WARDEN", "SNIPER_EXEC",
                                                 "POSITION_SIZER", "EXIT_MANAGER", "DEV_WATCHER"}
        or sets["ROLE_NAMES"] != sets["REQUIRED"] | {"WHALE_TRACKER", "VOLUME_ANALYST",
                                                    "X_SENTIMENT", "TG_SCANNER"}):
    raise ValueError("Roster mismatch")
report["mandatory"] = sorted(sets["REQUIRED"])
report["anchor_count"] = sum(map(len, anchors.values()))
print(json.dumps(report, indent=2))
