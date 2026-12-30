"""Offline amount checks on invented exact-input quotes. No app imports or requests."""
import ast
from collections import Counter
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
from math import ceil
from pathlib import Path
from types import SimpleNamespace

source = Path(__file__).resolve().parents[6] / "outputs/crypto_consensus/data/entry_quotes.py"
raw_source = source.read_bytes()
if sha256(raw_source).hexdigest() != "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c":
    raise ValueError("Source changed")
body = ast.parse(raw_source).body
U, S, T, POOL, BRIDGE, SECOND = ("1" * 31 + d for d in "234567")
candidate = SimpleNamespace(mint=T, pair=POOL, quote_mint=S, dex_id="pumpswap")
env = dict(Candidate=SimpleNamespace, USDC=U, WSOL=S, Unavailable=ValueError,
           mint_address=lambda s: s in (BRIDGE, SECOND))
# Only arithmetic and route predicates. Never compile a request, client, or app module.
pure = [n for n in body if n.lineno in (26, 27, 56, 86, 158)]
assert [n.lineno for n in pure] == [26, 27, 56, 86, 158]
exec(compile(ast.Module(pure, []), "static route", "exec"), env)
leg, = [n for n in body if getattr(n, "name", "") == "_leg"]
predicates = [n for n in leg.body if 305 <= n.lineno <= 321]
assert [n.lineno for n in predicates] == [305, 308, 311, 314, 315, 316, 318]
quote = compile(ast.Module(predicates, []), "quote fields", "exec")


def accepts(data, buy, amount):
    src, dst = (U, T) if buy else (T, U)
    args = dict(env, data=data, src=src, dst=dst, raw=amount)
    try:
        exec(quote, args)
        env["_route"](candidate, data, src, dst, amount, args["out"])
    except ValueError:
        return False
    return True


def step(src, dst, sent, received, pool, bps=10000):
    label = "Pump.fun Amm" if pool == POOL else "Raydium CLMM"
    info = dict(inputMint=src, outputMint=dst, inAmount=str(sent), outAmount=str(received),
                ammKey=pool, label=label)
    return dict(swapInfo=info, bps=bps)


def fixture(buy, amount, policy, split):
    src, dst = (U, T) if buy else (T, U)
    gross = 1_000_000 if buy else 480_000
    bps = 0 if policy == "zero" else 100
    charged = (amount if policy == "input" else gross) * bps // 10000
    sent = amount - charged if policy == "input" else amount
    returned = gross if policy == "input" else gross - charged
    denomination = src if policy in ("input", "net_output_named_input") else dst
    bridge_in, bridge_out = (sent, 8_000_000) if buy else (7_800_000, gross)
    a, b = (U, S) if buy else (S, U)
    bridge = [step(a, b, bridge_in, bridge_out, BRIDGE)]
    if split:
        bridge = [step(a, b, bridge_in // 2, bridge_out // 2, p, 5000) for p in (BRIDGE, SECOND)]
    path = (bridge + [step(S, T, bridge_out, gross, POOL)] if buy
            else [step(T, S, sent, bridge_in, POOL)] + bridge)
    fee = dict(feeBps=bps, feeMint=denomination)
    if policy != "net_output_named_input":
        fee["amount"] = str(charged)
    return dict(router="metis", swapMode="ExactIn", inputMint=src, outputMint=dst,
                inAmount=str(amount), outAmount=str(returned), priceImpact=0,
                slippageBps=74, otherAmountThreshold=str(ceil(Fraction(returned * 9926, 10000))),
                routePlan=path, feeBps=bps, feeMint=denomination, platformFee=fee)


results = Counter()


def check(name, condition):
    if not condition:
        raise AssertionError(name)
    results[name] += 1


for policy in ("zero", "input", "output", "net_output_named_input"):
    for split in (False, True):
        amount = 500000
        for buy in (True, False):
            d = fixture(buy, amount, policy, split)
            check("balanced", accepts(d, buy, amount))
            for delta in (-1, 1):
                check("wrong_requested_amount", not accepts(d, buy, amount + delta))
                for i in range(len(d["routePlan"])):
                    for k in ("inAmount", "outAmount"):
                        z = deepcopy(d)
                        entry = z["routePlan"][i]["swapInfo"]
                        entry[k] = str(int(entry[k]) + delta)
                        # Recompute the final credit independently. If gross drops by one
                        # and a rounded output fee also drops by one, the net is unchanged.
                        unchanged = False
                        if (k == "outAmount" and entry["outputMint"] == d["outputMint"]
                                and policy in ("output", "net_output_named_input")):
                            final = sum(int(t["swapInfo"]["outAmount"]) for t in z["routePlan"]
                                        if t["swapInfo"]["outputMint"] == d["outputMint"])
                            unchanged = ceil(Fraction(final * 99, 100)) == int(d["outAmount"])
                        check("same_net" if unchanged else "hop_gap", accepts(z, buy, amount) == unchanged)
                z = deepcopy(d)
                z["outAmount"] = str(int(d["outAmount"]) + delta)
                z["otherAmountThreshold"] = str(ceil(Fraction(int(z["outAmount"]) * 9926, 10000)))
                check("net_gap", not accepts(z, buy, amount))
            out = int(d["outAmount"])
            for change in (-2, -1, 0, 1, 2):
                m = int(d["otherAmountThreshold"]) + change
                ratio = Fraction(m, out)
                expected = (Fraction(9925,10000) <= ratio <= 1 and
                            abs(m - Fraction(out * 9926,10000)) < 1)
                check("minimum", accepts(dict(d, otherAmountThreshold=str(m)), buy, amount) == expected)
            for key, value in (("feeBps", 1), ("feeMint", S)):
                z = deepcopy(d)
                z["platformFee"][key] = value
                check("fee_header", not accepts(z, buy, amount))
            if policy in ("input", "output"):
                z = deepcopy(d)
                expected = int(d["platformFee"]["amount"])
                swaps = [s["swapInfo"] for s in d["routePlan"]]
                input_gap = amount - sum(int(s["inAmount"]) for s in swaps if s["inputMint"] == d["inputMint"])
                output_gap = sum(int(s["outAmount"]) for s in swaps if s["outputMint"] == d["outputMint"]) - out
                assert (input_gap, output_gap) == ((expected, 0) if policy == "input" else (0, expected))
                z["platformFee"]["amount"] = str(expected + 1)
                # A diagnostic if the optional amount purports to describe this same fee.
                check("contradictory_amount_accepted", accepts(z, buy, amount))
            if policy == "input":
                twice = ceil(Fraction(out * 99, 100))
                z = dict(d, outAmount=str(twice),
                         otherAmountThreshold=str(ceil(Fraction(twice * 9926, 10000))))
                check("double_fee_rejected", not accepts(z, buy, amount))
            amount = int(d["otherAmountThreshold"])
print(sum(results.values()), "synthetic checks", dict(results))
