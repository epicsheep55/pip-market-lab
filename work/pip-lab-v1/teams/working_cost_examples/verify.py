"""PIP-135 offline arithmetic. No prices, orders or network calls."""

from decimal import Decimal, ROUND_FLOOR
import json
from pathlib import Path
import re
import hashlib

ROOT = Path(__file__).resolve().parent
LAB = ROOT.parents[1]
P = 620_000
ONE = 10_000


def compare(bps, charge):
    proceeds = P * (ONE + bps) * (ONE - 30) // (ONE * (ONE + 30))
    check = Decimal(P) / Decimal("1.003") * (1 + Decimal(bps) / ONE) * Decimal("0.997")
    assert proceeds == int(check.to_integral_value(rounding=ROUND_FLOOR))
    two_fees = 2 * charge * 60 // 1000
    assert two_fees * 1000 == 2 * charge * 60
    return dict(move_bps=bps, after_pool_micro=proceeds, fees_micro=two_fees,
                change_micro=proceeds - P - two_fees)


def main():
    cases=[]
    for fee in (21_000, 50_000):
        moves=[compare(b,fee) for b in range(251)]
        boundary=next(i for i, x in enumerate(moves) if x["change_micro"] > 0)
        assert all(x["change_micro"] <= 0 for x in moves[:boundary])
        assert all(x["change_micro"] > 0 for x in moves[boundary:])
        cases.append(dict(lamports_per_side=fee, at_70=moves[70],
                          last_nonpositive=moves[boundary-1], first_positive=moves[boundary]))
    assert cases[0]["first_positive"]["move_bps"] == 102
    assert cases[0]["at_70"]["change_micro"] == -1915
    sources={}
    for name, terms in {
        'pool_charges/README.md': ['62¢ | +1.02% | +2.95% | −0.1915¢'],
        'field/README.md': ['minimum of 5 USDT','0.62','0.80'],
        'runs/day_close/Prices.md': ['60.8409¢','−1.7720¢','60.8570¢','−1.7559¢'],
        'fee_model/README.md': ['21,000 total','800,000 compute units'],
        'sol_cost/README.md': ['+6.6632','−7.2486','−4.9948'],
        'direct_hour/Plan.md': ['620,000 USDC','3,510 to 3,690'],
    }.items():
        raw=(LAB/name).read_bytes()
        assert all(t in raw.decode("utf-8") for t in terms),name
        sources[name]=hashlib.sha256(raw).hexdigest()
    assert 100_000 * 6129 // 100000 == 6129
    later_quote_differences={s:raw-P-6129 for s,raw in {"RAY":608409,"JUP":608570}.items()}
    assert list(later_quote_differences.values()) == [-17720,-17559]
    assert 66632-72486-21946-22148 == -49948
    assert 714-471 == 243
    for f in ROOT.glob('*.md'):
        for link in re.findall(r"\]\(([^)]*)\)", f.read_text(encoding='utf-8')):
            if link.startswith('https://'):
                continue
            if link.startswith('file:///'):
                link=link[8:]
            assert (f.parent/link).resolve().is_file(),link
    print(json.dumps(dict(date_utc="2026-12-28",capital_usd=8,principal_micro=P,sol_usd=60,
                          note="Hypothetical chart prices. Positive only if change strictly above zero.",
                          fee_cases=cases, observed_quote_minimum_less_modeled_costs_micro=later_quote_differences,
                          local_sha256=sources),indent=2))


if __name__ == "__main__":
    main()
