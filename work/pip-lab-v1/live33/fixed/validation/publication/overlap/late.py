"""Synthetic late-migration cross-check. Execute only the named pure definitions."""
import ast
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
import math
from pathlib import Path
from types import SimpleNamespace


def selected(name, names):
    root = Path(__file__).resolve().parents[3] / "operator/trial01/data"
    tree = ast.parse((root / (name + ".py")).read_bytes())
    tree.body = [node for node in tree.body if (
        isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in names.split()
        or isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) in names.split())]
    assert len(tree.body) == len(names.split())
    scope = dict(__name__="__main__", Fraction=Fraction, Decimal=Decimal,
                 dataclass=dataclass, math=math)
    exec(compile(tree, "<isolated clock check>", "exec"), scope)
    return scope


def verify():
    if not __debug__:
        raise ValueError("Assertions required")
    rate = selected("reference_rate", "PREVIEW_DEX_TTL Stamp Proof _integer _number _observation _stamp _fresh "
                    "capture reference_usdc")
    assert rate["PREVIEW_DEX_TTL"] == 90
    selector = selected("select_preview", "_number disconnected _reference preview_rate reference_options")
    token = SimpleNamespace(mint="synthetic", pair="pool", source="live", price=1, observed_at=990,
                            migration_at=999.5, quote_mint="USD", mint_check="verified",
                            token_program="legacy", mint_decimals=6, dex_id="pumpswap",
                            contract_safe=True, migration_verified=True,
                            migration_source="Solana finalized · PumpSwap",
                            entry_quote_raw=500000, quote_usdc_price=1.)
    book = dict(mode="live", execution="real", protective_stops_active=False, reference_only=True,
                funded=False, connected=False, armed=False, authorized=False, pending=False,
                positions=[], stale=[], halt_until=0)
    ns = 10**9
    for price_tick in (2, 8):
        price = rate["Stamp"](998, price_tick*ns, 0, 0)
        mint = rate["Stamp"](999, 9*ns, 0, 0)
        proof = rate["capture"](token, cycle=8, slot=500, block=500, raw_usdc=1,
                                mint_clock=mint, price_clock=price)
        guards = []
        reading = (1000, 10*ns)
        opts = selector["reference_options"](book, token, .5, mode="live", watching=True,
                    disarmed=lambda: True, cycle=8, proof=proof, clock=lambda:reading,
                    reference_usdc=rate["reference_usdc"], eligible=lambda *_:True,
                    priced=lambda *_:True, on_selected=guards.append)
        reading = (1004, 14*ns)
        assert opts and guards[0](token, *reading) is True
        for header, ttl in ((price, 60), (mint, 30)):
            assert rate["_fresh"](header, ttl, *reading, token.observed_at)
            assert not rate["_fresh"](header, ttl, *reading, token.migration_at)
    return dict(late_migrations_accepted=2, naive_header_checks_rejected=4)


if __name__ == "__main__":
    print(verify())
