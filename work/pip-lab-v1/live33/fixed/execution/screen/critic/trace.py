"""Static dependency checks for a screened candidate. No application imports."""
import ast
from hashlib import sha256
import json
from pathlib import Path


BASE = Path(__file__).resolve().parents[3]/"operator/trial01"
PINS = {
    "data/reference_rate.py":"37c09ff4f18595e576ad2f1419bc95fb6af028cb4388d853d9a9ceeda8697db4",
    "data/market_checks.py":"3112a83f42c7d31e0ff2592835ccc005e1e4bc6d3351692b46f90a4f53818a76",
    "data/select_preview.py":"355f917fdd44b66b73cfe0ae8a7a100e6f8b525c90657ff5ca9410f2b6ad8c12",
    "data/recheck.py":"752438ca6a201916a83621086ad9e605350414d74410f94b0e980ba3f3d7249c",
    "data/route_preview.py":"efb59ee8a97730fb2a1f86523f0d325b05612c7df2c2865377ef5723eb5a958b",
    "agents/proof.py":"74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
}


def check():
    selected = {"_observation","capture","reference_usdc","_fresh","migration_problem",
                "eligible","priced","_request","screen","reference_guard","review_guard",
                "bind_pair","recheck"}
    functions = {}
    for file,expected in PINS.items():
        data = (BASE/file).read_bytes()
        assert sha256(data).hexdigest()==expected
        for node in ast.walk(ast.parse(data)):
            if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) and node.name in selected:
                functions[node.name] = node
    assert functions.keys()==selected
    checks = {
        "_request":("asyncio.timeout(4.5)", "parse_float=Decimal","TimeoutError",
                    "stamp = (header_wall, headers_ns, age, date_age)"),
        "screen":("USDC in marks","cycle=cycle + 1","raw_usdc=inputs['raw']","proofs = (None,)"),
        "capture":("-180 <= block - slot <= 96","_stamp(price_clock, 60)","_stamp(mint_clock, 30)",
                   "Decimal(str(float(rate))) != rate"),
        "_fresh":("now < s.wall", "tick_ns < s.tick_ns", "elapsed = max(", "dex_at_headers + elapsed"),
        "reference_usdc":("proof != expected","type(a) is not type(b)", "return float(proof.raw_usdc)"),
        "eligible":("not migration_problem(c, now)","canonical_pump_address(c) is True"),
        "priced":("type(c.mint_decimals) is int", "number(usdc, 0.995, 1.005)"),
        "migration_problem":("c.migration_verified is not True","c.migration_pool != c.pair",
                             "c.migration_mint != c.mint","fresh(c.migration_at, now, MIGRATION_TTL)"),
        "reference_guard":("candidate is token","current_rate(candidate) == selected"),
        "review_guard":("type(raw) is int","current_rate(candidate,"),
        "recheck":("quote_problem(token, plan, now)", "guard(token, now, tick_ns) is True"),
    }
    for name,clauses in checks.items():
        body = ast.unparse(functions[name])
        for clause in clauses:
            assert clause in body,(name,clause)
    binding, = [ast.literal_eval(n.value) for n in functions["_observation"].body
                if isinstance(n,ast.Assign) and ast.unparse(n.targets[0])=="names"]
    assert binding==("mint","pair","dex_id","quote_mint","token_program","mint_check")
    return dict(pins=len(PINS),source_checks=sum(map(len,checks.values())),capture_cycle_delta=1,
                slot_delta=[-180,96],price_ttl=60,mint_ttl=30,observation_budget=90,
                migration_separately_required=True,proof_reconstructible_from_candidate_alone=False,
                limit="Source dependencies only. No fresh lookup, proof or authorization.")


if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True))
