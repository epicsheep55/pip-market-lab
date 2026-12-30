"""Read only pinned research definitions and test invented inputs. Python 3.12 -B -I -S."""
import asyncio
from dataclasses import replace
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
FROZEN = HERE.parents[2] / "live33/fixed/operator/trial04"
assert sys.version_info[:2] == (3, 12)
assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
assert not sys.flags.optimize
PINS = {
    "agents/market.py": "96F07DC35D0AC97749C7A732A4010063C40A6F955B38BE7C7CBC7FF9D33C87A3",
    "agents/common.py": "5C04527E02E06B2BD8E5DB500ADE250DE33AB10A4BF2A0FFDC930987E81115E1",
    "agents/proof.py": "74AFC5072B27FC5FB59E7AEA0496DF0A4A4B761B118E0614C2654A8BF25BF82B",
    "agents/registry.py": "A5B8273FFCAF78B432B5AE35D4A5339FE384FA2002354C7E9DFC032355F54B59",
    "agents/strength.py": "47E51F3F76C1B10B28AC01BE78A84BF2C99EE498DF4FB03C94319D52C2A43036",
    "agents/risk.py": "71896E665A3C56AD2041E4660CF2F9C9A3B78D2A449CD0D8F53035D0B15D7DEE",
    "agents/trade.py": "C15791F391A7998C796821523F381E0201C3B1361F05963ED600A21131C3298E",
    "core/models.py": "B1BC5172E354D3339C1969E4A73068C9B2937E055815557E25B8A9140353C66A",
    "core/voting_engine.py": "73EF1FC0ED406BC431DD96E211108BF8AA43F1E5782C311B58C007C7897E6470",
    "core/limits.py": "17D03D7FFDE33737F6D911CC6D08F207F347E2F776547DD8C6F6D231B05C54CB",
}
for path, digest in PINS.items():
    assert sha256((FROZEN / path).read_bytes()).hexdigest().upper() == digest, path
for pkg in ("agents", "core"):
    assert not (FROZEN / pkg / "__init__.py").read_bytes().strip()
sys.path.append(str(FROZEN))
from agents.common import Context
from agents.registry import VOTERS
from agents.strength import History, point, qualified, REQUIRED, usable
from core.models import Candidate, Plan
from core.limits import balance_limits
from core.voting_engine import tally

T = 20_000
# Fictional public labels and rounded example inputs, never a provider receipt.
base = Candidate(
    "asset", "TEST", 1.04, T, pair="pool", token_program="program",
    quote_mint="unit", dex_id="pumpswap", age_minutes=70, liquidity_usd=100_000,
    volume_5m=3000, volume_median_5m=1500, volume_windows=5,
    buys_5m=15, sells_5m=10, closes=(1.00, 1.02, 1.03), change_5m=2,
    mint_disabled=True, freeze_disabled=True, contract_safe=True, top10_pct=20,
    largest_pct=5, lp_locked_pct=100, creator="issuer", audit_at=T,
    whale_net_usd=900, whale_wallets=3, whale_dominance_pct=40,
    flow_wallets=12, wash_pct=10, buy_share_pct=60, seller_wallets=2,
    flow_at=T-2, sale_at=T-6, btc_change_pct=0, sol_change_pct=0,
    volatility_pct=5, macro_at=T, migration_verified=True, migration_at=T,
    migration_source="fixture", migration_pool="pool", migration_mint="asset",
    quote_at=T-3, exit_quote_at=T-1, entry_quote_raw=800_000,
    tokens_quote_raw=760_000, return_quote_raw=780_000, impact_pct=0.1,
    quote_pool="pool", quote_mint_in_scope="asset", quote_status="verified",
    quote_full=True, quote_usdc_price=1,
)
W, V, P, D, R = "WHALE_TRACKER", "VOLUME_ANALYST", "X_SENTIMENT", "TG_SCANNER", "RUG_GUARD"
assert set(VOTERS) - REQUIRED == {W, V, P, D}


def independent(c, first_price, first_depth):
    """Predictions restricted to the changes in this fixed fixture."""
    no = set()
    if c.flow_at is None:
        no.add(R)
    if c.flow_at is None or c.flow_wallets is None:
        no.update((W, V))
    if c.whale_dominance_pct is None:
        no.add(W)
    if c.wash_pct > 25:
        no.add(V)
    # Three prices are in cents. Square the positive depth inequality to
    # avoid reproducing the voter's floating point square root.
    if not (first_price < 102 < 104 and 101*first_price <= 10400 <= 112*first_price):
        no.add(P)
    for price in (102, 104):
        if F(100_000, first_depth)**2 * F(first_price, price) < F(95, 100)**2:
            no.add(D)
    return no


async def probe(label, first_price=100, first_depth=100_000, **change):
    c = replace(base, **change)
    def prior(cycle, age, price, depth):
        t = T - age
        return point(replace(base, price=price / 100, liquidity_usd=depth,
                             observed_at=t, audit_at=t), cycle, t)
    history = History(point(c, 3, T), (prior(1, 800, first_price, first_depth),
                                      prior(2, 400, 102, 100_000)), False, True)
    ctx = Context(c, Plan(0.80, 0.1016, 0.003), T, 8, 7.40, 0,
                  limits=balance_limits("8"), market=history)
    assert usable(ctx)
    votes = [await fn(ctx) for fn in VOTERS.values()]
    result = tally(votes)
    actual = {v["agent"] for v in votes if v["vote"] != "YES"}
    expected = independent(c, first_price, first_depth)
    assert not result.faults and actual == expected, (label, actual, expected)
    assert qualified(result) == (len(expected) <= 2 and R not in expected)
    return dict(case=label, no=sorted(actual), yes=result.yes,
                all_required=not bool(actual & REQUIRED), role_gate=qualified(result))


async def main():
    rows = [
        await probe("baseline"),
        await probe("participant count absent", flow_wallets=None),
        await probe("earliest price 0.75", first_price=75),
        await probe("both changes", first_price=75, flow_wallets=None),
        await probe("buyer share absent", whale_dominance_pct=None),
        await probe("churn 26 percent", wash_pct=26),
        await probe("earliest price 1.03", first_price=103),
        await probe("earliest depth 120000", first_depth=120_000),
        await probe("flow time absent", flow_at=None),
    ]
    assert [r["yes"] for r in rows] == [12, 10, 10, 8, 11, 11, 11, 11, 9]
    return dict(scope="synthetic direct strength voter checks only", comparisons=len(rows)*12,
                new_market_observations=0, rows=rows)


if __name__ == "__main__":
    data = json.dumps(asyncio.run(main()), indent=2) + "\n"
    target = HERE / "Result.json"
    if sys.argv[1:] == ["record"]:
        with target.open("x", encoding="utf-8", newline="\n") as f:
            f.write(data)
    else:
        assert sys.argv[1:] == [] and data == target.read_text(encoding="utf-8")
    print(data)
