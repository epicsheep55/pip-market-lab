"""PIP-461. Negative controls for a synthetic percent-only route diagnostic."""
import ast
from collections import Counter
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
from pathlib import Path


class Refused(ValueError):
    pass


def original(fixture):
    """Only the two route functions, with a synthetic address predicate."""
    # Initial installed digest equals this archived pre-change source.
    src = Path(__file__).resolve().parents[3] / "progress50/steps/screen/before/data/entry_quotes.py"
    raw = src.read_bytes()
    assert sha256(raw).hexdigest() == "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c"
    nodes = []
    for n in ast.parse(raw).body:
        if (isinstance(n, ast.FunctionDef) and n.name in ("_raw","_route") or
            isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) in ("_RAYDIUM","_DEXES")):
            nodes.append(n)
    assert len(nodes) == 4
    unit = ast.Module(body=nodes,type_ignores=[])
    assert not any(isinstance(n,(ast.Import,ast.ImportFrom,ast.Await)) for n in ast.walk(unit))
    ns = dict(Candidate=object, Unavailable=Refused, mint_address=lambda x:type(x) is str and bool(x),
              USDC=fixture("buy","direct")["src"], WSOL=fixture("buy","bridge")["c"].quote_mint)
    exec(compile(unit,"isolated public route check","exec"),ns)
    return ns["_route"]


def check(fixture, challenge):
    counts = Counter()
    route = original(fixture)

    def test(packet, group, good=False):
        copy = deepcopy(packet)
        verdict = challenge(packet)
        assert verdict == ("equivalent" if good else "hold"), (group, counts[group]+1)
        assert packet == copy, (group,"input changed")
        counts[group] += 1

    for side in ("buy","sale"):
        for kind in ("direct","bridge"):
            base = fixture(side,kind)
            steps = base["data"]["routePlan"]
            assert len(steps) == (1 if kind == "direct" else 2)
            assert all("bps" not in s and type(s["percent"]) is int and s["percent"] == 100 for s in steps)
            try:
                route(**deepcopy(base))
            except KeyError as err:
                assert err.args == ("bps",)
            else:
                raise AssertionError("no missing-bps refusal")
            canonical = deepcopy(base)
            for step in canonical["data"]["routePlan"]:
                step["bps"] = 10000
            assert route(**canonical) is None
            test(base,"controls",True)
            test(canonical,"explicit_bps")

            def edit(i):
                p = deepcopy(base)
                return p, p["data"]["routePlan"][i]

            for i in range(len(steps)):
                for percent in (*range(100), -1, 101, 99.9999999, 100.0, "100", True, None, Decimal("100")):
                    p,s = edit(i)
                    s["percent"] = percent
                    test(p,"wrong_percentage")
                p,s = edit(i)
                del s["percent"]
                test(p,"missing_percentage")
                for value in (None, 0, 9999, 10000, True, "10000"):
                    p,s = edit(i)
                    s["bps"] = value
                    test(p,"explicit_bps")
                for value in (None, [], [{}]):
                    p,s = edit(i)
                    s["candidateSwaps"] = value
                    test(p,"alternate_candidates")
                p,s = edit(i)
                s["unexpected_flag"] = False
                test(p,"unknown_step")
                p,s = edit(i)
                s["swapInfo"]["unexpected_flag"] = False
                test(p,"unknown_hop")
                p,s = edit(i)
                info = s["swapInfo"]
                info["inputMint"],info["outputMint"] = info["outputMint"],info["inputMint"]
                test(p,"reversed_hop")
                for key in ("inAmount","outAmount"):
                    p,s = edit(i)
                    s["swapInfo"][key] = str(int(s["swapInfo"][key])+1)
                    test(p,"broken_conservation")
                p,s = edit(i)
                p["data"]["routePlan"].insert(i,deepcopy(s))
                test(p,"duplicate_step")
                p,s = edit(i)
                s["swapInfo"]["ammKey"] = p["c"].mint
                test(p,"mint_as_pool")

            if kind == "bridge":
                bridge = 0 if side == "buy" else 1
                p,s = edit(bridge)
                s["swapInfo"]["ammKey"] = p["c"].pair
                test(p,"repeat_audited_pool")
                p,s = edit(bridge)
                s["swapInfo"]["label"] = "Pump.fun Amm"
                test(p,"unsupported_bridge")
                p,s = edit(bridge)
                p["data"]["routePlan"].reverse()
                test(p,"reordered")
                p,s = edit(bridge)
                # Preserve total inputs and outputs in a real split shape.
                # Even two portions totaling exactly 100 do not prove
                # individually precise basis-point shares.
                s["percent"] = 50
                other = deepcopy(s)
                for key in ("inAmount","outAmount"):
                    total = int(s["swapInfo"][key])
                    s["swapInfo"][key] = str(total//2)
                    other["swapInfo"][key] = str(total-total//2)
                p["data"]["routePlan"].insert(bridge+1,other)
                test(p,"balanced_split")
                p,s = edit(bridge)
                other = deepcopy(s)
                # A new middle asset makes three hops. Preserve every amount.
                s["swapInfo"]["outputMint"] = other["swapInfo"]["inputMint"] = "invented_intermediate"
                other["swapInfo"]["inAmount"] = s["swapInfo"]["outAmount"]
                p["data"]["routePlan"].insert(bridge+1,other)
                test(p,"third_asset_detour")
    return {"cases":sum(counts.values()), "groups":dict(counts),
            "original_missing_bps":4, "canonical_route_controls":4,
            "claim":"Only four hypothetical one-branch shapes reproduce canonical route arithmetic.",
            "limit":"This cannot establish provider behavior, address validity or a confirmed original false hold.",
            "live_authority":False, "verified_trades":0}
