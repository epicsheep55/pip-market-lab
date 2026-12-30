"""S1. Arithmetic and original disconnected voter functions only, no provider or client."""
import ast
import asyncio
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace


HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[2] / "live33/fixed"
READER = FIXED / "ideas/scope/lead/ballots.py"
DISPATCH = FIXED / "routing/control/dispatcher.py"
PINS = {
    HERE / "Plan.md": "6a91e780b57b2cc596beefd4146aa4867ef15a5b508e14a4e07d71b04dd97c8c",
    READER: "8244d41bdb9c80128b180a5a136369c361f0c84a8fe8e2b9472a7d9a404b93dc",
    DISPATCH: "0cf3d80ac1f59472fdd3fc8836aae873f0e2cf7e9f754a34a50eab06a34f3af9",
}
assert sys.version_info[:2] == (3, 12) and sys.flags.no_site and sys.flags.isolated
assert sys.dont_write_bytecode and __debug__
for source, pin in PINS.items():
    assert source.resolve() == source and sha256(source.read_bytes()).hexdigest() == pin

# The prior isolated harness pins trial02 and extracts the original REFERENCE,
# market(...) and both validate_route_price checks. No release entry point executes.
reader = runpy.run_path(str(READER))
book = reader["REFERENCE"]
assert book["equity"] == book["cash"] == 10 and book["risk_mode"] == "fixed"
assert book["reference_only"] is True and not any(book[k] for k in
    ("connected", "armed", "authorized", "funded", "pending"))
tree = ast.parse(DISPATCH.read_bytes())
measure, = [n for n in tree.body if getattr(n, "name", None) == "_order_measure"]
slippage, = [n.test for n in measure.body if isinstance(n, ast.If)
             and "invalid slippage threshold" in ast.unparse(n)]
bad_slippage = compile(ast.Expression(slippage), "<original Order slippage>", "eval")
scope = {"RUG_GUARD", "MACRO_CHIEF", "MIGRATION"}
now = reader["NOW"]


def guarantee(out):
    # Chosen fictional values comply with both the native sub-unit tolerance
    # and the stricter 74 bp research floor. Never round up an observed minimum.
    floor = (out * 9926 + 9999) // 10000
    assert not eval(bad_slippage, {}, dict(minimum=floor, out=out, bps=74))
    assert floor * 10000 >= out * 9926
    return floor


def inverse(floor):
    return (floor - 1) * 10000 // 9926 + 1


def band(raw, out, buy):
    minimum = guarantee(out)
    good = 97 * raw <= 100 * minimum <= 100 * out <= 103 * raw
    try:
        reader["within_band"](SimpleNamespace(raw=raw, buy=buy, price=1.), 6,
                              minimum, out, 1., usdc=1., checking_exit=not buy)
        frozen = True
    except ValueError:
        frozen = False
    assert good == frozen
    return frozen


def check_amounts():
    # Fixed six-decimal $1 token and par USDC. Independent exhaustive upper
    # envelope over every admissible nominal purchase output in that band.
    back = 500000 * 95 // 100 + 2 * 20000
    sale = inverse(back)
    lot = (sale * 100 + 102) // 103
    purchase = inverse(lot)
    assert guarantee(purchase) == lot and guarantee(sale) == back
    assert (purchase, lot, sale, back) == (507483, 503728, 518839, 515000)
    assert band(500000, purchase, True) and band(lot, sale, False)
    assert not band(guarantee(purchase - 1), sale, False)
    assert band(lot, sale - 1, False) and guarantee(sale - 1) == back - 1
    best = {}
    for nominal in range(485000, 515001):
        # Separate rounding implementation and exact integer common price band.
        entry = nominal - nominal * 74 // 10000
        if entry < 485000:
            continue
        max_sale = entry * 103 // 100
        max_return = max_sale - max_sale * 74 // 10000
        if 100 * max_return >= 97 * entry:
            best[nominal] = max_return
    assert min(n for n in best if best[n] >= back) == purchase
    assert best[purchase - 1] == back - 1 and max(best.values()) == 522628
    assert 500000 * 103 * 103 // 10000 == 530450 < 535000
    return dict(entry_in=500000, entry_out=purchase, guaranteed_lot=lot,
                reverse_in=lot, reverse_out=sale, reverse_min=back, after_two_fees=back-40000,
                tested_entry_outputs=30001, max_at_par_and_one_dollar=max(best.values()),
                universal_without_slippage=530450, noncalm_needed_at_par=535000)


async def check_votes(terms):
    base = replace(reader["candidate"](), liquidity_usd=25000., age_minutes=30.,
                   largest_pct=10., top10_pct=40., lp_locked_pct=99., seller_wallets=1,
                   sale_at=989., flow_at=994.)
    assert base.whale_wallets is None and base.flow_wallets is None
    candidate = replace(base, quote_full=True, quote_status="verified", quote_mint_in_scope=base.mint,
                        quote_pool=base.pair, entry_quote_raw=terms["entry_in"], quote_usdc_price=1.,
                        tokens_quote_raw=terms["guaranteed_lot"], return_quote_raw=terms["reverse_min"],
                        impact_pct=0., quote_at=995., exit_quote_at=998.)
    checks = {}

    async def test(name, c, *, expected, amount=500000, gas=20000, gate=False):
        result = await reader["cast"](c)
        actual = set(result["yes"]) & scope
        assert actual == expected, (name, actual, expected)
        assert result["amount_raw"] == amount and result["gas_micro"] == gas, name
        assert result["proof_at_voter_input"] is gate, name
        if amount == 500000:
            assert not result["planning_estimate_ok"]
        checks[name] = dict(target=amount, gas_each=gas, precondition=gate,
                            yes=result["yes"], total=result["yes_count"],
                            market_trio=actual == scope, planning_pass=result["planning_estimate_ok"])

    no_rug = scope - {"RUG_GUARD"}
    no_macro = scope - {"MACRO_CHIEF"}
    for label, c in [("reduced", candidate), ("full", reader["enriched"](candidate))]:
        await test(label, c, expected=scope, gate=True)
        assert checks[label]["total"] == (4 if label == "reduced" else 9)
        for depth, target in [(24999.99, 500000), (49999.99, 500000),
                              (50000, 750000), (100000, 750000 if label == "reduced" else 1000000)]:
            expected = no_rug if depth < 25000 else scope if depth < 50000 else no_macro
            await test(f"{label}_depth_{depth}", replace(c, liquidity_usd=depth),
                       expected=expected, amount=target, gate=depth >= 25000)
        await test(label + "_sale_missing", replace(c, sale_at=None), expected=no_rug)
        await test(label + "_sale_121s", replace(c, sale_at=now-121), expected=no_rug)
        await test(label + "_sale_120s", replace(c, sale_at=now-120), expected=scope, gate=True)
        await test(label + "_no_seller", replace(c, seller_wallets=0), expected=no_rug)
        await test(label + "_no_pair", replace(c, quote_full=False), expected=no_macro, gate=True)
        await test(label + "_reverse_one_less", replace(c, return_quote_raw=514999),
                   expected=no_macro, gate=True)
        await test(label + "_migration_failed", replace(c, migration_verified=False), expected={"RUG_GUARD"})
        await test(label + "_migration_unknown", replace(c, migration_verified=None),
                   expected=scope - {"MIGRATION"})
        await test(label + "_macro_missing", replace(c, btc_change_pct=None), expected=no_macro, gas=30000)
        await test(label + "_calm_edge", replace(c, btc_change_pct=-2., sol_change_pct=-3.,
                    volatility_pct=12.), expected=scope, gate=True)
        adverse = replace(c, liquidity_usd=100000., volatility_pct=13.)
        await test(label + "_noncalm", adverse, expected=no_macro, gas=30000, gate=True)
        # A deliberately impossible return tests where the summary stops.
        await test(label + "_noncalm_out_of_band_summary", replace(adverse, return_quote_raw=535000),
                   expected=scope, gas=30000, gate=True)
    await test("reduced_age_minimum", replace(candidate, age_minutes=10.), expected=scope, gate=True)
    await test("reduced_age_below", replace(candidate, age_minutes=9.99), expected=no_rug)
    await test("reduced_without_chart", replace(candidate, closes=()), expected=scope, gate=True)
    return checks


if __name__ == "__main__":
    amounts = check_amounts()
    votes = asyncio.run(check_votes(amounts))
    receipt = dict(scope="Synthetic diagnostic only. No observed votes, quotes, fees or authority.",
                   code=sha256(Path(__file__).read_bytes()).hexdigest(),
                   pins={p.name: h for p,h in PINS.items()},
                   release=reader["RELEASE"], trial02_manifest=reader["MANIFEST"],
                   terms=amounts, cases=votes)
    saved = HERE / "Result.json"
    raw = (json.dumps(receipt, indent=2) + "\n").encode()
    if sys.argv[1:] == ["save"]:
        with saved.open("xb") as out:
            out.write(raw)
    else:
        assert not sys.argv[1:] and saved.read_bytes() == raw
    print(len(votes), "reference ballots,", amounts["tested_entry_outputs"], "nominal outputs.",
          "Three required YES in both controls. No observation.")
