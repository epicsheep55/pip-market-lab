"""Isolated trial03 cost predicates, synthetic terms only. No collector imports."""

from __future__ import annotations

import ast
from decimal import Decimal, localcontext
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace


def _predicates():
    root = Path(__file__).resolve().parents[3] / "operator"
    pins = json.loads((root / "trial03.json").read_bytes())
    env = {"Decimal": Decimal, "localcontext": localcontext}
    for path, names in (
        ("core/models.py", "MAX_SLIPPAGE_PCT GAS_USD"),
        ("agents/common.py", "number fresh"),
        ("agents/proof.py", "QUOTE_TTL count quote_problem impact_text quoted_costs route_risk"),
    ):
        raw = (root / "trial03" / path).read_bytes()
        if sha256(raw).hexdigest() != pins[path]:
            raise ValueError("changed trial03 source")
        wanted = set(names.split())
        isolated = []
        for item in ast.parse(raw, filename=path).body:
            if isinstance(item, ast.FunctionDef):
                name = item.name
            elif isinstance(item, ast.Assign) and len(item.targets) == 1:
                name = getattr(item.targets[0], "id", None)
            else:
                continue
            if name in wanted:
                isolated.append(item)
                wanted.remove(name)
        if wanted:
            raise ValueError("missing staged predicate")
        exec(compile(ast.Module(body=isolated, type_ignores=[]), path, "exec"), env)
    if env["GAS_USD"] != 0.02:
        raise ValueError("reference estimate changed")
    return env["quoted_costs"], env["route_risk"]


def tests(fn) -> int:
    money, risk = _predicates()
    plan = SimpleNamespace(amount=0.60, gas_usd=0.02)
    pair = SimpleNamespace(mint="T", pair="P", quote_mint_in_scope="T", quote_pool="P",
                           quote_at=100, exit_quote_at=102, quote_full=True,
                           quote_status="verified", impact_pct=0.25,
                           entry_quote_raw=600_000, tokens_quote_raw=595_560)
    calls = 0
    # The generic Order fallback can clear the comparison. This does not
    # authorize the auditor to silently replace an absent measured rate.
    pair.quote_usdc_price = None
    pair.return_quote_raw = 610_000
    if money(pair, plan) != (600_000, 570_000, 40_000) or risk(pair, plan, 104):
        raise AssertionError("unbound reference behavior changed")
    for text in ("0.995", "0.9975", "0.99999999999999", "0.999999999999999",
                 "0.9999999999999999", "1", "1.0000000000000002",
                 "1.000000000000001", "1.00000000000001", "1.003", "1.005"):
        if Decimal(str(float(text))) != Decimal(text):
            raise AssertionError("non-round-tripping fixture")
        rate = Fraction(text)
        paid = 600_000 * max(1, rate)
        sale_rate = min(1, rate)
        pair.quote_usdc_price = float(text)
        output = fn(text)
        calls += 1
        if type(output) is not dict or set(output) != {"need95", "restore"}:
            raise AssertionError("unexpected threshold fields")

        def verify(back):
            pair.return_quote_raw = back
            d, net, fees = money(pair, plan)
            if (Fraction(d), Fraction(net), Fraction(fees)) != (
                    paid, back * sale_rate - 40_000, 40_000):
                raise AssertionError(("wrong economic quantities", text, back))
            refusal = risk(pair, plan, 104)
            earned = 20 * Fraction(net) >= 19 * paid
            if (not refusal) != earned or (refusal and "5% before rent" not in refusal):
                raise AssertionError(("unrelated refusal", text, back))
            return earned, net >= d

        for i, key in enumerate(("need95", "restore")):
            n = output[key]
            if type(n) is not int or verify(n - 1)[i] or not verify(n)[i]:
                raise AssertionError(("wrong first whole reverse", text, key, n))
        if verify(610_000) != (rate == 1, False):
            raise AssertionError(("flat return wrongly treated as par", text))

    for invalid in (None, False, 1, 1.0, 0.995, Decimal("1"), "", "1e0", "NaN",
                    "1\n", " 1", "0.99499999999999", "1.00500000000001",
                    "1.0000000000000001", "0.99999999999999999"):
        try:
            fn(invalid)
        except ValueError:
            calls += 1
        else:
            raise AssertionError(("accepted invalid rate", invalid))
    return calls
