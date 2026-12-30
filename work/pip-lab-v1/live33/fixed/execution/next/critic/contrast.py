"""Static comparison only. No fixture assembly or decoder invocation."""
import ast
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve()
BASE = HERE.parents[4]/"operator/trial02"
FILES = {
    HERE.parents[2]/"fixture.py":"e31c5b4a952da0fee20538d9a52b2341720a4a564aa652a38c8f230416ec4e10",
    BASE/"live/routes.py":"28ee43737ecb5b31823e6d7daa2fafa2117fb74f66d6fccf414feb7ba9837047",
    BASE/"data/route_preview.py":"efb59ee8a97730fb2a1f86523f0d325b05612c7df2c2865377ef5723eb5a958b",
    BASE/"tests/test_route_preview.py":"bee751d254172092ef18c16ee5ccf3511beab44f2ae3f1eee76cb20250e38f0a",
}


def check():
    funcs = {}
    for f,pin in FILES.items():
        binary = f.read_bytes()
        assert sha256(binary).hexdigest() == pin
        for node in ast.walk(ast.parse(binary)):
            if isinstance(node,ast.FunctionDef) and node.name in (
                "parse_stub","parse_build","measure","_base_accounts","reply"):
                funcs[node.name] = ast.unparse(node)
    old = funcs["parse_stub"]
    new = funcs["parse_build"]
    assert "swapInstruction" not in old and "otherAmountThreshold" in old
    assert "data.keys() <= env['_BUILD_FIELDS']" in old
    assert "payload['swapInstruction']" in new
    assert "_base_accounts(ix, owner, input_mint, output_mint, token_program)" in new
    assert "(raw_in, raw_out, slip, fee, extra) == (amount, out, slippage_bps, 0, 0)" in new
    assert "_match(ix.accounts" in funcs["_base_accounts"]
    assert "parse_build(data, point, src, dst, raw, SLIP" in funcs["measure"]
    assert "raw * 200" in funcs["reply"]
    # Noninjective 75-bps ceiling minimum, independent of synthetic token scale.
    for nominal in (500000,100_000_000):
        minimum = lambda out: out-out*3//400
        assert minimum(nominal) == minimum(nominal-1)
        assert minimum(nominal-2) == minimum(nominal)-1
        assert minimum(nominal+1) == minimum(nominal)+1
    return dict(pins=len(FILES),nominals=[500000,499999],same_minimum=496250,
                old_stub_reads_inner=False,parser_binds_input_output=True,
                parser_binds_owner=True,limit="Static distinctions only.")
