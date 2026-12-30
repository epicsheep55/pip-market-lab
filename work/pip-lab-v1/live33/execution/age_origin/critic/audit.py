"""PIP-461. Integer bounds on time inherited from HTTP metadata, never a market clock."""
import ast
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from types import SimpleNamespace as Box

HERE = Path(__file__).resolve()
BASE = HERE.parents[4]/"progress50/steps/screen/before"
# Byte matches against the public staged files performed at the time of review.
PINS = {
    BASE/"agents/common.py": "5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1",
    BASE/"agents/proof.py": "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
    BASE/"data/entry_quotes.py": "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
    HERE.parents[2]/"next/data/market_checks.py": "65acf1deecaf8cc8637b98f82b8e4b1c2150732d63e27a878492b63b82094f24",
}
N, T = 10**9, 1700000000
Q = N//4


def clock_rules():
    nodes = []
    for path, pin in PINS.items():
        data = path.read_bytes()
        assert sha256(data).hexdigest() == pin
        tree = ast.parse(data)
        if path.name == "entry_quotes.py":
            leg, = [n for n in tree.body if getattr(n,"name","") == "_leg"]
            text = ast.unparse(leg)
            assert text.index("at = time.time()") < text.index("await _request(")
            assert text.count("ttl=8") == 2
            assert "quote_at=at, exit_quote_at=back_at" in ast.unparse(tree)
        elif path.name == "market_checks.py":
            text = ast.unparse(tree)
            assert "max(age, date_age) + elapsed_ns / 1000000000 > ttl" in text
            assert "-5 <= (date_age :=" in text
        else:
            for n in tree.body:
                if isinstance(n,ast.FunctionDef) and n.name in ("count","fresh","number","quote_problem"):
                    nodes.append(n)
                if isinstance(n,ast.Assign) and ast.unparse(n.targets[0]) == "QUOTE_TTL":
                    nodes.append(n)
    assert len(nodes)==5
    env = dict(Decimal=Decimal,Candidate=Box,Plan=Box)
    exec(compile(ast.Module(nodes,[]),"<isolated quote checks>","exec"),env)
    assert env["QUOTE_TTL"] == 60
    def problem(buy,sale,review):
        c = Box(quote_at=T+buy/N,exit_quote_at=T+sale/N,quote_full=True,quote_status="verified",
                mint="asset",quote_mint_in_scope="asset",pair="pool",quote_pool="pool",
                entry_quote_raw=500000,tokens_quote_raw=992600,return_quote_raw=486374,
                quote_usdc_price=None,impact_pct=.25)
        return env["quote_problem"](c,Box(amount=.5),T+review/N)
    return problem


def origin(dispatch, wait, tail, date_seconds, age_seconds):
    """Offsets in integer ns. Date is a whole-second offset from an integer epoch."""
    header = dispatch + wait
    date = date_seconds*N
    age = 0 if age_seconds is None else age_seconds*N
    if not (-5*N <= header-date <= 8*N and 0 <= age <= 8*N and tail >= 0):
        return None
    # Two separate margins avoid duplicating the reader's combined age expression.
    if header+tail > date+8*N or tail > 8*N-age:
        return None
    proxy = min(date,header-age)
    assert proxy == (header+tail) - (max(age,header-date)+tail)
    effective = min(dispatch,proxy)
    assert 0 <= dispatch-effective <= max(0,8*N-wait-tail)
    return proxy,effective


def check():
    problem = clock_rules()
    counts = Counter()
    for d, wait, tail, age, offset in product(range(0,N,Q),(0,Q,N,2*N),(0,Q,N,2*N),
                                              (None,0,1,5,7,8),range(-5,10)):
        result = origin(d,wait,tail,(d+wait)//N-offset,age)
        if result is None:
            counts["held_by_transport"] += 1
            continue
        proxy, effective = result
        if proxy < d:
            counts["earlier_proxy"] += 1
        elif proxy == d:
            counts["equal"] += 1
        else:
            counts["earlier_dispatch"] += 1
            assert effective == d
    assert sum(counts.values()) == 5760
    # Age dominates Date. At review the dispatch age is 55 s, proxy age is 60.75 s.
    buy, corrected = origin(0,Q,2*Q,-4,6)
    assert buy == corrected == -23*Q
    assert problem(0,9*Q,55*N) == ""
    assert problem(corrected,9*Q,55*N) == "Entry quote expired or missing"
    assert problem(corrected,9*Q,corrected+60*N) == ""
    assert problem(0,9*Q,60*N) == ""
    assert problem(0,9*Q,60*N+Q) == "Entry quote expired or missing"
    # Dispatch earlier than BOTH metadata proxies. Replacing it unconditionally adds 0.75 s.
    newer, capped = origin(0,7*Q,Q,1,1)
    assert (newer,capped) == (3*Q,0)
    assert problem(newer,9*Q,60*N+Q) == ""
    assert problem(capped,9*Q,60*N+Q) == "Entry quote expired or missing"
    # One Date second can contain a later actual creation and an earlier dispatch.
    assert origin(Q,2*Q,Q,0,None) == (0,0)
    assert 0 < Q < 2*Q < 3*Q  # Date, dispatch, hypothetical generation, header
    # Both timings can pass individually yet proxy ordering may reverse or exceed 12 s.
    late_sale = origin(9*Q,Q,Q,2,6)[1]
    assert late_sale == -14*Q and problem(0,9*Q,4*N) == ""
    assert problem(0,late_sale,4*N) == "Entry and exit quotes do not belong to one check"
    older_entry = origin(0,Q,Q,-7,0)[1]
    assert problem(0,6*N,7*N) == ""
    assert problem(older_entry,6*N,7*N) == "Entry and exit quotes do not belong to one check"
    assert origin(0,0,0,-8,8) == (-8*N,-8*N)
    assert origin(0,0,1,-8,8) is None
    return dict(grid=sum(counts.values()),counts=dict(counts),source_pins=len(PINS),
                review_seconds=55,proxy_age_seconds=60.75,dispatch_extension_seconds=5.75,
                naive_replacement_extension_seconds=.75,upper_bound_seconds=8,
                ordering_counterexamples=2,network_calls=0,approval_granted=False,
                limit="Stable clocks and HTTP metadata only. Whole seconds cannot establish market generation time.")


if __name__ == "__main__":
    print(json.dumps(check(),sort_keys=True))
