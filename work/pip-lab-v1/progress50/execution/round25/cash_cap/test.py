"""Synthetic fixtures plus a static comparison of public constants."""
import ast
from pathlib import Path
from runpy import run_path

rule = run_path(str(Path(__file__).with_name("rule.py")))
check = rule["check"]
native = "So11111111111111111111111111111111111111112"
stable = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
legacy = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
modern = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
coin = "1" * 31 + "2"
pool = "1" * 31 + "3"
tested = 0


def assignments(file):
    tree = ast.parse(file.read_text(encoding="utf-8-sig"))
    return {stmt.targets[0].id: stmt.value for stmt in tree.body
            if isinstance(stmt, ast.Assign) and isinstance(stmt.targets[0], ast.Name)}


lab = Path(__file__).resolve().parents[4]
static = lab.parents[1] / "outputs" / "crypto_consensus" / "live"
routes = assignments(static / "routes.py")
tokens = assignments(static / "tokens.py")
# TOKEN_PROGRAM is an external library constant. Use the lab's public SPL ID.
assert ast.unparse(tokens["TOKEN_PROGRAM"]) == "str(SPL_ID)"
spl = ast.literal_eval(assignments(lab / "watch_lots" / "match.py")["PROGRAMS"])[0]
protected = set()
for item in routes["_PROTECTED"].elts:
    if isinstance(item, ast.Starred):
        assert ast.unparse(item) == "*DEX_PROGRAM.values()"
        protected.update(ast.literal_eval(routes["DEX_PROGRAM"]).values())
    elif item.id == "TOKEN_PROGRAM":
        protected.add(spl)
    else:
        protected.add(ast.literal_eval((routes | tokens)[item.id]))
if set(rule["_RESERVED"]) != protected or len(protected) != 13:
    raise AssertionError("protected public IDs changed")
print("13 protected identities matched in one static comparison")


def expect(row, errors=(), validator=check):
    global tested
    before = repr(row)
    actual = validator(row)
    if type(actual) is not tuple or actual != errors or before != repr(row):
        raise AssertionError((tested, errors, actual))
    tested += 1


market = dict(mint=coin, pool=pool)
path = rule["check_path"]
expect(market)
expect(dict(mint="2" * 44, pool="z" * 43))
expect(dict(market, quote_mint=False, token_program=None))
expect(None, ("identity_record",))
expect({}, ("identity_mint", "identity_pool"))
expect(dict(market, pool=coin), ("identity_collision",))
invalid = [None, [], {}, True, 42, coin.encode(), "", coin[1:], "2" * 32,
           "1" + coin, "z" * 44, "2" * 45, coin + " ", " " + pool,
           "1" * 31 + "０", "1" * 31 + "O", "1" * 31 + "0",
           "1" * 31 + "I", "1" * 31 + "l", "1" * 32, legacy, modern, native, stable]
invalid.extend(sorted(protected.difference(invalid[-5:])))
for bad in invalid:
    expect(dict(market, mint=bad), ("identity_mint",))
    expect(dict(market, pool=bad), ("identity_pool",))
print(tested, "market checks passed")
markets = tested
for quote in (stable, native):
    for program in (legacy, modern):
        expect(dict(quote_mint=quote, token_program=program), (), path)
expect(None, ("identity_path",), path)
expect(market, ("identity_quote", "identity_program"), path)
for bad in (None, [], {}, 1, False, coin, pool, stable.lower(), legacy.lower(),
            native + " ", modern + " ", "1" * 32):
    expect(dict(quote_mint=bad, token_program=legacy), ("identity_quote",), path)
    expect(dict(quote_mint=native, token_program=bad), ("identity_program",), path)
expect(dict(quote_mint=modern, token_program=native),
       ("identity_quote", "identity_program"), path)
for leg in ("buy", "sale"):
    for reserved in sorted(protected):
        row = dict(quote_mint=native, token_program=modern)
        row[leg] = {"steps": [{"pool": pool}, {"pool": reserved}]}
        expect(row, ("identity_step_pool",), path)
    row[leg] = {"steps": [{"pool": pool}, {"pool": "1" * 31 + "4"}]}
    expect(row, (), path)
print(tested - markets, "path checks passed")
print(tested, "synthetic checks passed,", tested + 1, "including static comparison")
