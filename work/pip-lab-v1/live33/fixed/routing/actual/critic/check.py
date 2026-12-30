"""Pure trial03 receipt and eligibility counterexamples. No reader or transport execution."""
from __future__ import annotations
import ast
from contextvars import ContextVar
from dataclasses import replace
from decimal import Decimal, localcontext
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace as Row


HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[2]
TRIAL = FIXED / "operator/trial03"
MANIFEST = "0cd31789e02ca0b91632ead1fa7fa9c918ba423d8d8a282d56f06716bb5f11c6"
FIXTURE = "357596129afa5604c1393c9b35330bb85dbbe5d4f226260a97ba878b149c3f17"


def need(test, message):
    if not test:
        raise AssertionError(message)


def load():
    manifest = TRIAL.with_suffix(".json").read_bytes()
    helper = (FIXED / "execution/next/witness.py").read_bytes()
    need(__debug__ and sha256(manifest).hexdigest() == MANIFEST
         and sha256(helper).hexdigest() == FIXTURE, "different fixture source")
    pins = {name[:-3]: pin for name, pin in json.loads(manifest).items() if name.endswith(".py")}
    # Reuse only the pinned definition extractor and artificial direct-pool
    # setup. The fixture runner, client, requests and asynchronous code are absent.
    nodes = [n for n in ast.parse(helper).body if n.lineno <= 18 or 41 <= n.lineno <= 104]
    ns = dict(__name__="__main__", TRIAL=TRIAL, PINS=pins)
    exec(compile(ast.Module(nodes, []), "<trial03 fixture setup>", "exec"), ns)
    w = Row(**ns)
    e = w.select("data/entry_quotes", "_SLIP _raw _impact _route _DEXES _RAYDIUM _BridgeMismatch "
                 "_reject_split_detour _split_seen _split_code _note_split",
                 ContextVar=ContextVar, MAX_SLIPPAGE_PCT=w.models.MAX_SLIPPAGE_PCT,
                 _impact_text=w.proof.impact_text, **w.pick(w.market, "Unavailable mint_address"), **w.T)
    preview = w.select("data/route_preview", "SLIP ImpactLimit measure priced eligible",
                       parse_build=w.routes.parse_build, number=w.common.number,
                       MAX_SLIPPAGE_PCT=w.models.MAX_SLIPPAGE_PCT, Unavailable=w.market.Unavailable,
                       canonical_pump_address=w.migration.canonical_pump_address,
                       **w.pick(w.proof, "migration_problem impact_text"),
                       **w.pick(w.band, "Intent Blocked validate_route_price"), **w.T)
    gates = w.select("data/select_preview", "disconnected _number _reference")
    proof = w.select("agents/proof", "QUOTE_TTL count quote_problem", number=w.common.number,
                     fresh=w.common.fresh)
    tree = ast.parse((TRIAL / "data/entry_quotes.py").read_bytes())
    leg, = [n for n in tree.body if getattr(n, "name", "") == "_leg"]
    enrich, = [n for n in tree.body if getattr(n, "name", "") == "enrich_quotes"]
    # Use the exact Order receipt conditions and route call only. Stop before
    # the _BridgeMismatch handler, which belongs to the operational reader.
    block = [n for n in leg.body if 393 <= n.lineno <= 410]
    branch, = [n for n in leg.body if n.lineno == 411]
    block += branch.body
    need(not any(isinstance(t, (ast.Await, ast.Import, ast.ImportFrom))
                 for n in block for t in ast.walk(n)), "impure receipt")
    order = compile(ast.Module(block, []), "<trial03 Order receipt>", "exec")
    guard, = [n.test for n in enrich.body if n.lineno == 483]
    check_guard = compile(ast.Expression(guard), "<guarded reference refusal>", "eval")
    second, = [n for n in ast.walk(enrich) if isinstance(n, ast.Call)
               and getattr(n.func, "id", "") == "_leg" and n.lineno == 508]
    need(ast.unparse(second.args[-1]) == "tokens", "different reverse source")
    c = w.models.Candidate(w.mint, "LAB", 1., 999., pair=w.pool, quote_mint=w.tokens.USDC,
                           dex_id="pumpswap", token_program=w.tokens.TOKEN_PROGRAM, mint_decimals=6,
                           mint_check="verified", source="live", migration_verified=True, migration_at=999.,
                           migration_pool=w.pool, migration_mint=w.mint, contract_safe=True,
                           migration_source="Solana finalized · PumpSwap")
    need(preview.eligible(c, 1000.) and preview.priced(c, 1.), "fixture eligibility")
    need((e._SLIP, preview.SLIP) == (74, 75), "slippage drift")
    return w, e, preview, gates, proof, order, check_guard, c


def check():
    w, e, preview, gates, proof, order, check_guard, c = load()
    book = dict(mode="live", execution="real", funded=True, reference_only=True,
                pending=False, connected=False, armed=False, authorized=False,
                positions=[], stale=[], protective_stops_active=False, halt_until=0)
    selected = [gates._reference(book, "live", True, size) for size in (.4, .6)]
    guarded = [not eval(check_guard, dict(reference_guard=object(), preview=build, narrow_bridge=False))
               for build in (False, True)]
    need(selected == [False, True] and guarded == [False, True], "selector changed")

    def data(method, sell, raw, nominal=None):
        out = raw if nominal is None else nominal
        src, dst = (c.mint, c.quote_mint) if sell else (c.quote_mint, c.mint)
        if method == "Build":
            return w.direct.direct_build(sell, raw, out, w.point_a, c.token_program, c.pair)
        info = dict(inputMint=src, outputMint=dst, ammKey=c.pair, label="Pump.fun Amm",
                    inAmount=str(raw), outAmount=str(out))
        return dict(inputMint=src, outputMint=dst, inAmount=str(raw), outAmount=str(out),
                    otherAmountThreshold=str((out*9926+9999)//10000), slippageBps=74,
                    priceImpactPct="0.001", router="metis", swapMode="ExactIn",
                    routePlan=[dict(bps=10000, swapInfo=info)])

    def receipt(method, sell, raw, body):
        src, dst = (c.mint, c.quote_mint) if sell else (c.quote_mint, c.mint)
        if method == "Order":
            scope = vars(e) | dict(c=c, data=body, src=src, dst=dst, raw=raw)
            exec(order, scope)
            minimum, impact = scope["minimum"], scope["impact"]
        else:
            e._route(c, body, src, dst, raw, e._raw(body["outAmount"]))
            minimum, impact = preview.measure(body, w.point_a, c, src, dst, raw, usdc=1.)
        need(0 <= impact <= 1., "unexpected impact")
        return minimum

    def refused(method, sell, raw, body):
        try:
            receipt(method, sell, raw, body)
        except w.market.Unavailable:
            return True
        return False

    rows = []
    mismatches = threshold_probes = collisions = wrong_first = 0
    for method, bps in (("Order", 74), ("Build", 75)):
        for raw in (400000, 600000):
            lot = receipt(method, False, raw, data(method, False, raw))
            need(lot*10000 == raw*(10000-bps), "entry lot")
            # Both distinct nominal outputs have the same ceiling first minimum.
            need(receipt(method, False, raw, data(method, False, raw, raw-1)) == lot,
                 "expected same minimum")
            collisions += 1
            other = 1000000-raw
            different = data(method, False, other)
            need(receipt(method, False, other, different) > 0
                 and refused(method, False, raw, different), "wrong first binding")
            wrong_first += 1
            for wrong in (lot-1, lot+1, raw):
                alt = data(method, True, wrong)
                need(receipt(method, True, wrong, alt) > 0 and refused(method, True, lot, alt),
                     ("wrong reverse binding", method, raw, wrong))
                mismatches += 1
            accepted = []
            for sell, amount in ((False, raw), (True, lot)):
                lower, remainder = divmod(amount * (10000-bps), 10000)
                upper = lower + int(remainder != 0)
                valid = {upper} if method == "Build" else {lower, upper}
                body = data(method, sell, amount)
                for threshold in range(lower-1, upper+2):
                    changed = body | dict(otherAmountThreshold=str(threshold))
                    need(refused(method, sell, amount, changed) == (threshold not in valid),
                         ("one-unit boundary", method, amount, threshold))
                    threshold_probes += 1
                    if sell and threshold in valid:
                        accepted.append(threshold)
            # This display can be fabricated using the gross input on the sale.
            # No field in the candidate independently records the reverse input.
            gross_return = receipt(method, True, raw, data(method, True, raw))
            row = replace(c, quote_at=1000., exit_quote_at=1002.1, quote_pool=c.pair,
                          quote_mint_in_scope=c.mint, quote_status="verified", quote_full=True,
                          entry_quote_raw=raw, tokens_quote_raw=lot, return_quote_raw=gross_return,
                          impact_pct=.1, quote_usdc_price=1. if method == "Build" else None)
            need(not proof.quote_problem(row, w.models.Plan(raw/1000000, .10), 1002.2),
                 "structural summary now proves the reverse input")
            rows.append(dict(method=method, requested_bps=bps, input=raw, reverse_lot=lot,
                             accepted_reverse_minima=accepted))

    # Unlike the fixed Build decoder, Order validates the response's reported
    # bps separately from the request hint. It can accept a 75-bps reply.
    for raw in (400000, 600000):
        reply = data("Order", False, raw) | dict(slippageBps=75, otherAmountThreshold=str(raw*9925//10000))
        need(receipt("Order", False, raw, reply) == raw*9925//10000, "reported Order bps")
        need(refused("Order", False, raw, reply | dict(slippageBps=76)), "bps cap lost")
        build = data("Build", False, raw) | dict(slippageBps=74, otherAmountThreshold=str(raw*9926//10000))
        need(refused("Build", False, raw, build), "Build accepted another bps")
    return dict(receipts=rows, threshold_probes=threshold_probes, wrong_first_refused=wrong_first,
                wrong_reverse_refused=mismatches, same_lot_collisions=collisions,
                summaries_without_reverse_input=len(rows), order_75_bps_acceptances=2,
                size_gate_40=selected[0], size_gate_60=selected[1], guarded_order_allowed=guarded[0],
                guarded_build_form_allowed=guarded[1], requests=0, retries=0)


if __name__ == "__main__":
    print(check())
