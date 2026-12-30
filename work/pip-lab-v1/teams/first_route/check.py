"""Python 3.12, offline. Parse a fixed list of source texts. Never import the app."""
import ast
import hashlib
import itertools
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
STAGE = HERE.parents[1] / "entry_clock" / "boundary3" / "scratch"
RECEIPT = HERE / "Receipt.json"
FILES = (
    "agents/strength.py", "agents/registry.py", "agents/market.py", "agents/proof.py",
    "core/pipeline.py", "data/migration.py", "data/entry_quotes.py", "data/route_preview.py",
    "live/admission.py", "live/tokens.py", "live/exchange.py", "live/routes.py", "live/preflight.py",
)


def require(ok, label):
    if not ok:
        raise SystemExit("Evidence check failed for " + label)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


require(sys.version_info[:2] == (3, 12), "Python 3.12")
require(sys.argv[1:] in ([], ["--record"]), "arguments")
texts = {f: (STAGE / f).read_bytes() for f in FILES}
trees = {f: ast.parse(v.decode("utf-8-sig"), filename=f) for f, v in texts.items()}
checks = {}


def check(file, scope, *terms):
    """Check normalized syntax in a named function, excluding comments."""
    nodes = [n for n in ast.walk(trees[file])
             if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == scope]
    require(len(nodes) == 1, scope)
    code = ast.unparse(nodes[0])
    for index, term in enumerate(terms, 1):
        require(term in code, f"{file} {scope} part {index}")
    checks[f"{file} {scope}"] = [nodes[0].lineno, nodes[0].end_lineno, len(terms)]
    return nodes[0]


def assignment(file, symbol):
    nodes = [n for n in trees[file].body if isinstance(n, (ast.Assign, ast.AnnAssign))
             and any(isinstance(t, ast.Name) and t.id == symbol
                     for t in (n.targets if isinstance(n, ast.Assign) else [n.target]))]
    require(len(nodes) == 1, symbol)
    return nodes[0].value


# Evidence chain from the mandatory voter to the exact pool of both fresh builds.
required = assignment("agents/strength.py", "REQUIRED")
require("MIGRATION" in ast.literal_eval(required.args[0]), "required migration voter")
voters = assignment("agents/registry.py", "VOTERS")
require(any(k.value == "MIGRATION" and ast.unparse(v) == "migration"
            for k, v in zip(voters.keys, voters.values)), "voter registry")
check("agents/strength.py", "qualified", "REQUIRED <= ", "v['vote'] == 'YES'")
check("agents/market.py", "migration", "migration_problem(c, ctx.now)", "vote('MIGRATION', False")
check("agents/proof.py", "migration_problem", "c.migration_verified is not True",
      "c.migration_pool != c.pair", "c.migration_mint != c.mint", "c.dex_id != 'pumpswap'")
check("data/migration.py", "_pump_pool", "b'pool-authority'", "bytes(2)", "bytes(base), bytes(quote)")
check("data/migration.py", "enrich_migration", "c.quote_mint not in (WSOL, USDC)",
      "str(pool) != c.pair", "_raw('pool', pool_data, str(_SWAP)", "not bonding[48]",
      "curve_quote != (bytes(32) if c.quote_mint == WSOL else bytes(quote))",
      "state[8:203] != expected", "_reserve('quote reserve', other, TOKEN_PROGRAM, quote, pool)")
check("core/pipeline.py", "_routes", "token.quote_mint != USDC or market_session(book)", "preview=True")
check("live/admission.py", "pair", "(USDC, self.mint) if self.buy else (self.mint, USDC)")
check("live/admission.py", "entry_for", "if market:", "require(qualified(decision)",
      "verified.approved", "audited_pool=c.pair")
check("live/tokens.py", "program_for", "TOKEN_PROGRAM if mint in (USDC, WSOL) else candidate_program")
check("data/entry_quotes.py", "_route", "1 <= len(items) <= 6", "if portions or pool != c.pair",
      "label not in _RAYDIUM", "raise _BridgeMismatch(bridge_issue")
check("data/entry_quotes.py", "_leg", "_route(c, data, src, dst, raw", "route_preview.measure(")
check("data/route_preview.py", "measure", "decoded.candidate_pools != {c.pair}",
      "if c.quote_mint == USDC:", "len(decoded.plan) != 1", "('Pump.fun Amm', c.pair, src, dst, 10000)")
check("live/exchange.py", "route_for", "'taker': owner", "'maxAccounts': '36'",
      "'dynamicSwap': 'false'", "'wrapAndUnwrapSol': 'false'", "'dexes': DEXES")
check("live/exchange.py", "check_order", "route.candidate_pools == {order.audited_pool}",
      "reverse.candidate_pools == {order.audited_pool}", "book.owner, dst, src, route.minimum",
      "_check_return_accounts(", "Decimal('.95')", "await preflight(rpc, book.owner, route")
check("live/exchange.py", "_check_return_accounts", "if WSOL in tokens:", "in forward.setup")

# The local venue grammar and the specific account block accepted by both Pump tags.
R, P = "live/routes.py", "live/preflight.py"
tags = ast.literal_eval(assignment(R, "_TAGS"))
cap = ast.literal_eval(assignment(R, "_MAX_STEPS"))
ray = ast.literal_eval(assignment("data/entry_quotes.py", "_RAYDIUM"))
require(cap == 6 and tags == {105: "Raydium", 26: "Raydium CLMM", 46: "Raydium CP",
                              193: "Pump.fun Amm", 194: "Pump.fun Amm"}, "venue tags and step cap")
require(set(ray) == {tags[t] for t in (105, 26, 46)}, "Raydium bridge names")
check(R, "parse_build", "payload['swapMode'] == 'ExactIn'", "payload['transactionVersion'] == 0",
      "(amount, out, slippage_bps, 0, 0)", "1 <= count == len(items) <= _MAX_STEPS")
check(R, "_setup", "allowed = {output}", "allowed.add(WSOL)", "ix.data == b'\\x01'")
check(R, "_prepare", "payload.get('cleanupInstruction') is None",
      "payload.get('tipInstruction') is None", "payload.get('otherInstructions', []) == []")
check(R, "_base_accounts", "data[:8] in (_ROUTE, _SHARED)", "not shared and WSOL not in (m_in, m_out)",
      "authority = owner", "authority = str(Pubkey.find_program_address")
check(R, "_steps", "tag in _TAGS", "data[offset] == 0", "mints[end] = WSOL", "and start == 0",
      "candidate_program != TOKEN_2022 or not candidate_pools", "candidate_pools.add(pool)",
      "offset == len(data) and (not accounts)", "all((v == 10000 for v in fractions.values()))")
venue = check(R, "_venue", "not uses_2022 or tag in (193, 194)", "_require(authority == owner)",
              "(dst, src) if tag == 193 else (src, dst)", "quote in (WSOL, USDC)",
              "base not in (WSOL, USDC)", "rw, ro = ((None, True), (None, False))")
branch, = [n for n in ast.walk(venue) if isinstance(n, ast.If)
           and ast.unparse(n.test) == "tag in (193, 194)"]
block, = [n.value for n in branch.body if isinstance(n, ast.AugAssign)]
roles = []
for n in block.elts:
    if isinstance(n, ast.Starred):
        require(ast.unparse(n.value) == "vaults", "vault pair")
        roles.extend(["rw", "rw"])
    elif isinstance(n, ast.Tuple) and isinstance(n.elts[0], ast.Constant):
        require(ast.unparse(n.elts[1]) == "False", "fixed readonly")
        roles.append("fixed")
    else:
        roles.append(ast.unparse(n))
require(roles[-2:] == ["(owner, True, True)", "(JUPITER, False)"], "trailing account roles")
native = roles[:-2]
require(native == ["(pool, True)", "(owner, True)", "fixed", "(base, False)", "(quote, False)",
                   "(ata(owner, base, candidate_program), True)", "(ata(owner, quote), True)",
                   "rw", "rw", "(candidate_program, False)", "token", "(SYSTEM, False)",
                   "rw", "ro", "rw", "fixed", "(program, False)"], "native block")
writes = [i for i, name in enumerate(native, 1) if name == "rw" or name.endswith(", True)")]
official = json.loads((HERE / "Official.json").read_bytes())["instructions"]
matches = sorted(k for k, v in official.items() if v["primary_accounts"] == len(native)
                 and v["writable"] == writes and v["signers"] == [2] and v["user"] == 2)
require(matches == ["buy_exact_quote_in_v2", "buy_v2", "sell_v2"]
        and all(official[name]["volume"] == 13 for name in matches), "documented v2 positions")
init = official["init_user_volume_accumulator"]
require(init["payer"] != init["user"] and init["signers"] == [init["payer"]], "distinct initializer roles")

# Native balance equation and the narrow list of user-funded setup accounts.
check(P, "_validate", "len({owner, src, dst, WSOL}) == 4", "USDC in (src, dst)",
      "ix == _create(owner, mint, program)", "recheck_route(")
check(P, "_compiled", "message.header.num_required_signatures == 1",
      "message.account_keys[0] == payer", "*route.setup, route.swap", "len(wire) <= 1232")
check(P, "_pump_2022", "quote in (USDC, WSOL)", "side.label == 'Pump.fun Amm'",
      "len(state) in _POOL_SIZES", "ata(pool, mint, program)")
check(P, "_prepare", "mints = (src, dst, WSOL)", "ancillary = sorted(writable.difference(addresses))",
      "sizes = {mint: ata_size(programs[mint]) for mint in created}", "sum((rents[size] for size in sizes.values()))",
      "'getFeeForMessage'", "'simulateTransaction'", "'addresses': addresses",
      "_account(after[0], SYSTEM, 0, 0)[0] == sol - rent - cost", "deltas.get(WSOL, 0) == 0")

# Count only ordered sequences of venue labels for the preview envelope, ignoring balances,
# account and packet limits. No enumerated sequence is evidence of an available quote.
families = {}
for direction, program, quote in itertools.product(("buy", "return"), ("SPL", "2022"), ("USDC", "WSOL")):
    target = 193 if direction == "buy" else 194
    n = 0
    for length in ([0] if quote == "USDC" else range(1, cap)):
        for bridge in itertools.product((105, 26, 46), repeat=length):
            seq = bridge + (target,) if direction == "buy" else (target,) + bridge
            require(len(seq) <= cap and sum(tags[x] == "Pump.fun Amm" for x in seq) == 1,
                    "single target within bridge label envelope")
            n += 1
    require(n == (1 if quote == "USDC" else 363), "label envelope")
    families[f"{program} {quote} {direction}"] = n

# Arbitrary integer units only. A positive incremental debit is sufficient even if tiny.
cases = []
for setup, extra, topup, start_shift in itertools.product((0, 3, 8), (0, 1, 11), (0, 2), (0, 1)):
    start, cost = 100, 7
    after = start + start_shift - cost - setup - extra - topup
    passes = after == start - setup - cost
    require(passes == (start_shift == extra + topup), "native balance sensitivity")
    cases.append((extra, topup, start_shift, passes))
require(not any(ok for x, _, drift, ok in cases if not drift and x > 0), "missing storage")
require(any(ok for x, _, drift, ok in cases if drift and x > 0), "net equality ambiguity")

fingerprints = {f: digest(v) for f, v in texts.items()}
review = (HERE / "skeptic/Staged.sha256").read_text(encoding="utf-8-sig").splitlines()
require(len(review) == 11 and len(set(review)) == 11, "independent manifest count")
for line in review:
    expected, path = line.split("  ")
    require(fingerprints.get(path.removeprefix("../../../entry_clock/boundary3/scratch/")) == expected,
            "independent manifest agreement")
receipt = {
    "scope": "Static staged source and official interface notes only. No verification of CPI or chain state.",
    "source_sha256": fingerprints,
    "evidence_sha256": {f: digest((HERE / f).read_bytes()) for f in
                        ("check.py", "Official.json", "skeptic/Staged.sha256", "skeptic/Challenge.md")},
    "function_lines_start_end_and_syntax_check_count": checks,
    "independent_source_hashes_matched": len(review),
    "local_venue_tags": tags,
    "apparent_native_block_writable_positions": writes,
    "matching_pump_interfaces_by_layout": matches,
    "preview_label_sequences_upper_bound_each_direction_before_physical_limits": families,
    "abstract_balance_cases": len(cases),
    "same_start_extra_storage_cases": sum(bool(x) and not drift for x, _, drift, ok in cases),
    "same_start_extra_storage_passes": sum(ok for x, _, drift, ok in cases if not drift and x > 0),
    "different_start_extra_storage_passes": sum(ok for x, _, drift, ok in cases if drift and x > 0),
}
raw = (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode()
if sys.argv[1:] == ["--record"]:
    with RECEIPT.open("xb") as handle:
        handle.write(raw)
require(RECEIPT.read_bytes() == raw, "frozen receipt")
print("PASS", len(fingerprints), "source files,", len(checks), "functions,", len(cases), "integer cases")
print("Receipt SHA-256", digest(raw))
