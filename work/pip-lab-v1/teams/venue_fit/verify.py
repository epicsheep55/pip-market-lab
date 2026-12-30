"""Verify the venue matrix against public program text and published study packages.

No app code is loaded or run. Archives are checked as opaque bytes.
"""
import ast
from hashlib import sha256
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
APP = ROOT / "outputs/crypto_consensus"
LOCK = HERE / "Sources.json"
CHECKS = {
    "core/models.py": ('VETOES = frozenset({"RUG_GUARD", "MACRO_CHIEF"})', 'APPROVALS = 10'),
    "core/voting_engine.py": ("yes >= APPROVALS and not vetoes and not errors",
                              "if market is not None:", "qualified(d) and usable(ctx)"),
    "core/spot_research.py": ("A pass is a research flag.", "REFERENCE_SIZE = .82"),
    "data/discovery.py": ("# wrapped SOL", "# native USDC", "mint in SKIP"),
    "data/direct_pools.py": ('("Raydium", "Raydium CLMM", "Raydium CP")',
                             'c.pair == pool and c.dex_id == "raydium" and c.quote_mint == USDC'),
    "data/feeds.py": ('c.dex_id in ("pumpswap", "raydium") and c.quote_mint in (USDC, WSOL)',
                      'batch.research_quotes = tuple(pool)', 'full = usable if len(usable) >= limit else ordered'),
    "data/entry_quotes.py": ('c.mint in (USDC, WSOL)', 'c.token_program == TOKEN_2022 and c.dex_id != "pumpswap"',
                             'if portions or pool != c.pair or label not in _DEXES[c.dex_id]',
                             'raise _BridgeMismatch(bridge_issue', 'return replace(empty, quote_at=at'),
    "agents/strength.py": ('MARKET = "strength-pool-v1"', 'ORIGINAL = "flip12-v1"', 'REQUIRED <= {'),
    "agents/market.py": ('issue = migration_problem(c, ctx.now)', 'return vote("MIGRATION", False'),
    "agents/proof.py": ('c.dex_id != "pumpswap"', 'MIGRATION_TTL = 90',
                        'if net < debit * Decimal(".95"):', 'if c.impact_pct > MAX_SLIPPAGE_PCT:'),
    "agents/risk.py": ('if c.migration_verified is not None and (issue := migration_problem(c, ctx.now)):',
                       'MIN_LOCKED = 99', 'MAX_TOP10 = 40', 'MAX_SINGLE = 10'),
    "data/migration.py": ('return result(None, "outside PumpSwap coverage")', 'if str(pool) != c.pair:',
                          'raise _Rejected("bonding curve incomplete")',
                          'return result(True, "completed curve and active canonical pool", stamp)'),
    "data/route_preview.py": ('if decoded.candidate_pools != {c.pair}:',
                              '("Pump.fun Amm", c.pair, src, dst, 10_000)'),
    "live/tokens.py": ('tag in (18, 19)', 'seen == {18, 19}', 'parsed.mint_authority is None',
                       'parsed.freeze_authority is None', 'parsed.decimals <= 18'),
    "live/routes.py": ('payload["swapMode"] == "ExactIn"', 'USDC in (input_mint, output_mint)',
                       'mints[end] = WSOL', 'not uses_2022 or tag in (193, 194)',
                       'quote in (WSOL, USDC) and base not in (WSOL, USDC)', 'authority == owner',
                       'Token-2022 requires a single candidate leg', 'Decimal(impact).copy_abs() <= Decimal("0.01")',
                       'minimum == (out * (10000 - slippage_bps) + 9999) // 10000'),
    "live/exchange.py": ('SLIPPAGE = 75', 'route.candidate_pools == {order.audited_pool}',
                         'reverse.candidate_pools == {order.audited_pool}',
                         'dst, src, route.minimum', 'fresh(started, time.time(), 20)'),
    "live/admission.py": ('require(qualified(decision)', '0 < fee <= FEE_CAP',
                          'cost <= min(limits.max_entry, equity / 10)',
                          'proceeds - (fee + FEE_CAP) * unit_fee >= debit * D(".95")',
                          'require(net_exit > cost * D(".85")', 'numerator * D(".97")'),
    "live/preflight.py": ('FEE_CAP = 50_000', 'RENT_CAP = 5_000_000', '_POOL_SIZES = (287, 301)'),
    "core/limits.py": ('capital * Decimal(".05")', 'capital * Decimal(".10")'),
    "agents/trade.py": ('allocation = "0.075"', 'cap = min(limits.max_entry, cash, equity / 10)'),
}
STUDIES = (
    "outputs/Pip-Leap/Depth/Method.md", "outputs/Pip-Leap/Ranges/Plan.md", "outputs/Pip-Leap/Paths/Plan.md",
    "work/pip-leap/architecture/depth/interior.py", "work/pip-leap/architecture/pathchoice/decisions.py",
    "work/pip-leap/architecture/sizing_pairs/Method.md", "work/pip-leap/architecture/normal/Guide.md",
    "work/pip-lab-v1/teams/onchain/quotes/README.md", "work/pip-lab-v1/teams/tape/README.md",
    "work/pip-lab-v1/teams/fee_tests/README.md",
)
KITS = ("Depth/Depth-kit.zip", "Ranges/Range-kit.zip", "Paths/Path-kit.zip")


def require(condition, name):
    if not condition:
        raise ValueError(name)


def literal(src, name):
    nodes = [n.value for n in ast.parse(src).body if isinstance(n, ast.Assign)
             and any(isinstance(t, ast.Name) and t.id == name for t in n.targets)]
    require(len(nodes) == 1, name)
    return ast.literal_eval(nodes[0])


def measure():
    hashes = {}
    def get(p):
        name = p.relative_to(ROOT).as_posix()
        require(p.is_file() and p.resolve() == p and not p.is_symlink(), name)
        b = p.read_bytes()
        hashes[name] = sha256(b).hexdigest()
        return b

    source = {}
    for name, snippets in CHECKS.items():
        text = get(APP / name).decode("utf-8-sig")
        require(all(s in text for s in snippets), name)
        source[name] = text
    tags = literal(source["live/routes.py"], "_TAGS")
    programs = literal(source["live/routes.py"], "DEX_PROGRAM")
    require(tags == {105:"Raydium", 26:"Raydium CLMM", 46:"Raydium CP",
                     193:"Pump.fun Amm", 194:"Pump.fun Amm"}, "venue tags")
    require(set(programs) == set(tags.values()) and len(set(programs.values())) == 4, "program set")
    require(literal(source["live/routes.py"], "_MAX_STEPS") == 6, "route length")
    required = next(n.value for n in ast.parse(source["agents/strength.py"]).body
                    if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "REQUIRED")
    require(ast.literal_eval(required.args[0]) == {
        "MIGRATION", "RUG_GUARD", "MACRO_CHIEF", "DEV_WATCHER", "LIQUIDITY_WARDEN",
        "POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER"}, "mandatory roles")
    studies = {name:get(ROOT / name).decode("utf-8-sig") for name in STUDIES}
    require("def path(info,asset,style,reverse=False,amount=PRINCIPAL)" in studies[STUDIES[3]], "size input")
    paper = studies[STUDIES[4]]
    require(literal(paper, "TICKETS") == (820000,420000,620000), "paper targets")
    require("return n*9925//10000" in paper, "paper rounding")
    for kit in KITS:
        file = ROOT / "outputs/Pip-Leap" / kit
        expected = get(file.parent / "SHA256SUMS.txt").decode("utf-8-sig").splitlines()
        require(sha256(get(file)).hexdigest() + "  " + file.name in expected, kit)
    return dict(files=hashes, app_sources=len(CHECKS), fragments=sum(map(len, CHECKS.values())),
                studies=len(STUDIES), kits=len(KITS), tags=tags)


def main():
    data = measure()
    body = json.dumps(data, indent=2, sort_keys=True).encode("ascii") + b"\n"
    if sys.argv[1:] == ["--freeze"]:
        with LOCK.open("xb") as stream:
            stream.write(body)
    else:
        require(len(sys.argv) == 1, "arguments")
    require(LOCK.read_bytes() == body, "source digest mismatch")
    print(data["app_sources"], "public code files,", data["fragments"], "source fragments,",
          data["studies"], "study files,", data["kits"], "published packages verified")
    print("Source receipt SHA-256", sha256(body).hexdigest())


if __name__ == "__main__":
    main()
