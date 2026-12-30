"""Offline graph proof for synthetic reserves. Read only pinned public Python source."""
import ast
from hashlib import sha256
from itertools import product
from pathlib import Path

root = Path(__file__).resolve().parents[6] / "outputs/crypto_consensus/data"


def read(file, digest):
    body = (root/file).read_bytes()
    assert sha256(body).hexdigest() == digest
    return {n.lineno:n for n in ast.walk(ast.parse(body)) if isinstance(n,ast.stmt)}


m = read("migration.py", "fda17e49f6c5e224151e967cc180f585bc17a48fa2fafe5dd7473cd92d8b15a9")
q = read("entry_quotes.py", "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c")
r = read("route_preview.py", "efb59ee8a97730fb2a1f86523f0d325b05612c7df2c2865377ef5723eb5a958b")
assert ast.unparse(m[127].value) == "_pump_pool(base, quote)"
assert ast.unparse(m[128].test) == "str(pool) != c.pair"
assert ast.unparse(m[165].test) == "state[8:203] != expected"
assert [ast.unparse(m[i].value.args[-2]) for i in (169,170)] == ["base","quote"]
assert ast.unparse(q[164].value) == "(src, WSOL, dst) if c.quote_mint == WSOL else (src, dst)"
assert "pool != c.pair" in ast.unparse(q[212].test)
assert ast.unparse(r[85].test) == "decoded.candidate_pools != {c.pair}"
assert ast.unparse(r[90].test) == "len(decoded.plan) != 1"

# Every pool has precisely two synthetic reserve assets. Each direction can be absent.
C, W, T = "USDC", "WSOL", "candidate"
reserves = {"cash":(C,T), "wrapped":(W,T), "bridge":(C,W),
            "other_cash":(C,T), "other_wrapped":(W,T)}
edges = [(pool,a,b) for pool,pair in reserves.items() for a,b in (pair,pair[::-1])]


def shortest(offers, audited, src, dst):
    # Only the audited pool may exchange the candidate. No inferred reverse edge.
    graph = {C:set(), W:set(), T:set()}
    for pool,a,b in offers:
        if pool not in reserves or {a,b} != set(reserves[pool]):
            continue
        if T in (a,b) and pool != audited:
            continue
        graph[a].add(b)
    seen, todo = {src}, [(src,0)]
    for node,dist in todo:
        if node == dst:
            return dist
        for nxt in graph[node]-seen:
            seen.add(nxt)
            todo.append((nxt,dist+1))
    return None


checks = 0
for flags in product((False,True),repeat=len(edges)):
    offers = {edge for edge,active in zip(edges,flags) if active}
    for src,dst in ((C,T),(T,C)):
        direct = ("cash",src,dst) in offers
        need = {("bridge",C,W),("wrapped",W,T)} if src == C else {("wrapped",T,W),("bridge",W,C)}
        assert shortest(offers,"cash",src,dst) == (1 if direct else None)
        assert shortest(offers,"wrapped",src,dst) == (2 if need <= offers else None)
        checks += 2
for src,dst in ((C,T),(T,C)):
    for p in ("wrapped","bridge","other_cash"):
        assert shortest({(p,src,dst)},"wrapped",src,dst) is None
        checks += 1
assert checks == 4102
print("3 source pins matched. 4096 directional reachability checks and 6 false direct claims passed.")
