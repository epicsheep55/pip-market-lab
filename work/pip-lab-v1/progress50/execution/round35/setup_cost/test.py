"""Offline bridge label checks. No application import, network or asynchronous calls."""
import ast
import sys
from hashlib import sha256
from itertools import product
from pathlib import Path
from types import SimpleNamespace as NS

assert __debug__ and sys.version_info[:2] == (3, 12)
root = Path(__file__).resolve().parents[6] / "outputs/crypto_consensus"


def read(file, digest):
    raw = (root / file).read_bytes()
    assert sha256(raw).hexdigest() == digest
    return ast.parse(raw)


quotes = read("data/entry_quotes.py", "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c")
routes = read("live/routes.py", "28ee43737ecb5b31823e6d7daa2fafa2117fb74f66d6fccf414feb7ba9837047")
preview = read("data/route_preview.py", "efb59ee8a97730fb2a1f86523f0d325b05612c7df2c2865377ef5723eb5a958b")
pipe = read("core/pipeline.py", "0f7c8f9d2bf3f9bc37c0ba3f0b6a4f797208dbccdcf432e1a5aadf6086ec8687")
assert "'dexes': DEXES" in ast.unparse(preview)
assert "DEXES = ','.join(DEX_PROGRAM)" in ast.unparse(routes)
assert ast.unparse(pipe).index("preview=True") < ast.unparse(pipe).index("narrow_bridge=True")
assert "not book.get('reference_only')" in ast.unparse(pipe)
assign = {n.targets[0].id: n.value for n in quotes.body if isinstance(n, ast.Assign)}
ray = ast.literal_eval(assign["_RAYDIUM"])
V, L, C = ray
P = "Pump.fun Amm"
assert ray == ("Raydium", "Raydium CLMM", "Raydium CP")
assert not set((*ray, P)) & set(ast.literal_eval(assign["_EXCLUDE"]).split(","))
program, = [n.value for n in routes.body if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == "DEX_PROGRAM"]
assert {ast.literal_eval(k) for k in program.keys} == {*ray, P}

# Run only pinned, pure route validation and literal exclusion selection.
class Rejected(ValueError):
    pass


class Mismatch(Rejected):
    def __init__(self, reason, **kwargs):
        super().__init__(reason)


U, W, T = "stable", "wrapped", "token"
mock = NS(dex_id="pumpswap", quote_mint=W, mint=T, pair="target")
env = dict(USDC=U, WSOL=W, Candidate=NS, mint_address=lambda value: value == "bridge",
           Unavailable=Rejected, _BridgeMismatch=Mismatch, __builtins__={
               k: vars(sys.modules["builtins"])[k] for k in
               "abs all any bool dict enumerate int isinstance len list set str sum tuple type zip".split()})
pure = [n for n in quotes.body if (isinstance(n, ast.FunctionDef) and n.name in ("_raw", "_route"))
        or (isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) in ("_RAYDIUM", "_DEXES", "_EXCLUDE"))]
assert len(pure) == 5
exec(compile(ast.Module(pure, []), "<pure label validation>", "exec"), env)
leg, = [n for n in quotes.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "_leg"]
filters = [n for n in leg.body if 278 <= n.lineno <= 285]
assert [n.lineno for n in filters] == [278, 282, 283, 285]
hints = compile(ast.Module(filters, []), "<label hints only>", "exec")
text = ast.unparse(leg)
for part in ("'excludeDexes': exclude", "now < pace.next_alternate", "pace.next_alternate = now + _BATCH_SECONDS",
             "retry = 'v4' if exc.clmm_detour else 'cp'", "retry = 'clmm' if src == USDC else 'v4'"):
    assert part in text
assert "deadline = time.monotonic() + _BATCH_SECONDS" in ast.unparse(quotes)
assert "extra and src == USDC" in ast.unparse(quotes)


def allowed(buy, narrow=False, alt=""):
    ctx = dict(env, src=U if buy else T, alternate=alt, c=mock, narrow_bridge=narrow)
    exec(hints, ctx)
    excluded = set(ctx["exclude"].split(","))
    assert P not in excluded
    return set(ray) - excluded


def accepted(label, buy):
    path = [U, W, T] if buy else [T, W, U]
    steps = []
    for a, b in zip(path, path[1:]):
        bridge = U in (a, b)
        steps.append(dict(bps=10000, swapInfo=dict(inputMint=a, outputMint=b,
                          label=label if bridge else P, ammKey="bridge" if bridge else mock.pair,
                          inAmount="1", outAmount="1")))
    try:
        env["_route"](mock, dict(routePlan=steps), path[0], path[-1], 1, 1)
    except Rejected:
        return False
    return True


bad = (P, "Pump.fun", "Whirlpool", "Orca V2", "Raydium Launchlab", "Raydium V4", "raydium", "Unknown")
for buy, label in product((True, False), ray + bad):
    assert accepted(label, buy) == (label in ray)
for buy in (True, False):
    for alt, label in zip(("v4", "clmm", "cp"), ray):
        assert allowed(buy, alt=alt) == {label}
all_pairs = set(product(ray, repeat=2))
assert all(accepted(b, True) and accepted(s, False) for b, s in all_pairs)


def pairs(narrow):
    # Either leg may use the one alternate. A second alternate cannot fit the same batch.
    b, s = allowed(True, narrow), allowed(False, narrow)
    rb = allowed(True, alt="clmm") if narrow else allowed(True, alt="cp") | allowed(True, alt="v4")
    rs = allowed(False, alt="v4" if narrow else "cp")
    return set(product(b, s)) | set(product(rb, s)) | set(product(b, rs))


assert (allowed(True), allowed(False)) == ({V, L}, {V})
assert (allowed(True, True), allowed(False, True)) == ({V}, {L})
generic, narrow = pairs(False), pairs(True)
assert generic == {(V,V), (L,V), (C,V), (V,C), (L,C)}
assert narrow == {(V,L), (L,L), (V,V)}
assert all_pairs - (generic | narrow) == {(C,L), (C,C)}
print("9 accepted label pairs, 16 unsupported bridge legs rejected. Conditional pair counts 5 generic, 3 narrow, 7 combined.")
