"""Synthetic truth table, conditional on reaching the quote selector. No app imports."""
import ast
from itertools import product
from pathlib import Path
from types import SimpleNamespace as S

root = Path(__file__).resolve().parents[6] / "outputs/crypto_consensus"
USDC, WSOL, MARKET = "cash", "wrapped", "strength-pool-v1"
TOKEN_2022, TOKEN_PROGRAM = "restricted", "original"


def market_session(book):
    return (book.get("entry_strategy") == MARKET and book.get("authorized") is True
            and book.get("funded") is True)


def funded(book, token):
    return (book.get("armed") is True and book.get("authorized") is True
            and book.get("funded") is True and not book.get("reference_only")
            and book.get("pending") is False and book.get("positions") == []
            and token.migration_verified is True)


def preview_market(c, now):
    return (c.source == "live" and c.dex_id == "pumpswap" and c.quote_mint in (WSOL, USDC)
            and not migration_problem(c, now) and canonical_pump_address(c) is True
            and ((c.token_program == TOKEN_2022 and c.mint_check == "verified · restricted routes")
                 or (c.token_program == TOKEN_PROGRAM and c.mint_check == "verified")))


def select(token, book, time):
    return ((token.quote_mint != USDC or market_session(book))
            and preview_market(token, time.time()))


def priced(c, usdc):
    return (type(c.mint_decimals) is int and 0 <= c.mint_decimals <= 18
            and number(c.price, 1e-20) and number(usdc, .995, 1.005))


def number(x, low=0, high=1e20):
    return type(x) in (int, float) and low <= x <= high


def migration_problem(c, now):
    return c.migration_verified is not True or not c.matched or not 0 <= now-c.stamp <= 90


def canonical_pump_address(c):
    return c.canonical


def index(file):
    return {n.lineno:n for n in ast.walk(ast.parse(file.read_bytes())) if isinstance(n,ast.stmt)}


# Compare our pure expressions with the static source before any synthetic cases.
local = {n.name:n.body[0].value for n in ast.parse(Path(__file__).read_bytes()).body
         if isinstance(n,ast.FunctionDef) and isinstance(n.body[0],ast.Return)}
p = index(root/"core/pipeline.py")
r = index(root/"data/route_preview.py")
q = index(root/"data/entry_quotes.py")
for name, expr in (("market_session",p[284].value),("funded",p[509].test),
                   ("select",p[519].test),("preview_market",r[29].value),
                   ("priced",r[56].value),("number",index(root/"agents/common.py")[35].value)):
    assert ast.dump(local[name]) == ast.dump(expr), name
assert p[519] in p[509].body and p[521] in p[519].body
assert p[521].value.value.keywords[0].arg == "preview" and p[521].value.value.keywords[0].value.value is True
assert [k.arg for k in p[527].value.value.keywords] == ["narrow_bridge"]
assert not p[528].value.value.keywords
assert r[24].value.value.endswith("/swap/v2/build") and r[25].value.value == 75
assert index(root/"data/market_checks.py")[28].value.value.endswith("/swap/v2/order")
assert ast.unparse(q[256].value) == "route_preview.BUILD if preview_point else QUOTE"
assert ast.unparse(q[403].test) == "preview and (not route_preview.priced(c, usdc))"
assert isinstance(q[404],ast.Raise) and isinstance(q[274],ast.Return)
assert q[301].value.value.args[2].id == "QUOTE"
assert any(isinstance(n,ast.Assign) and ast.unparse(n)=="_SLIP = 74" for n in q.values())
assert r[81].value.func.id == "parse_build" and r[105].value.func.id == "validate_route_price"
assert index(root/"agents/strength.py")[9].value.value == MARKET
assert index(root/"agents/proof.py")[10].value.value == 90
assert ast.unparse(q[367].test).endswith("or rate != c.quote_usdc_price)")
assert p[775].value.func.id == "check_preview_rate"
assert ast.unparse(q[424].value.keywords[-1].value) == "usdc if point else None"
assert [n.lineno for n in p[519].body] == [521]
assert [n.lineno for n in q[263].body] == [264,268,272,273,274]
assert isinstance(p[495],ast.If) and "token.migration_verified is False" in ast.unparse(p[495].test)

fixed = S(time=lambda: 100)
base = dict(source="live",dex_id="pumpswap",quote_mint=WSOL,migration_verified=True,
            stamp=10,matched=True,canonical=True,token_program=TOKEN_PROGRAM,
            mint_check="verified",mint_decimals=6,price=1.0)
selected = set()
for a,b,f,ref,pending,held,verified,market,direct in product((False,True), repeat=9):
    token = S(**dict(base,migration_verified=True if verified else None,quote_mint=USDC if direct else WSOL))
    book = dict(armed=a,authorized=b,funded=f,reference_only=ref,pending=pending,
                positions=[1] if held else [],entry_strategy=MARKET if market else "flip12-v1")
    use = funded(book,token) and select(token,book,fixed)
    assert use == (all((a,b,f,verified)) and not any((ref,pending,held)) and (market or not direct))
    if use:
        selected.add((book["entry_strategy"],token.quote_mint))
assert selected == {(MARKET,USDC),(MARKET,WSOL),("flip12-v1",WSOL)}
for change in (dict(source="mock"),dict(dex_id="raydium"),dict(quote_mint="other"),
               dict(stamp=9),dict(stamp=101),dict(matched=False),dict(canonical=1),
               dict(token_program=TOKEN_2022),dict(mint_check="verified · restricted routes")):
    assert not preview_market(S(**dict(base,**change)),100)
assert preview_market(S(**dict(base,token_program=TOKEN_2022,mint_check="verified · restricted routes")),100)
for rate, valid in ((.995,True),(1.005,True),(.9949,False),(1.0051,False),(None,False),(True,False)):
    assert priced(S(**base),rate) is valid
for decimals in (True,-1,19):
    assert not priced(S(**dict(base,mint_decimals=decimals)),1.0)
print("512 conditional selector cases, 3 previews, 509 order paths. 19 eligibility and pricing checks.")
