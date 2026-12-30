"""PIP-144. Offline fixed examples. Whole microdollars except where indicated."""
from fractions import Fraction as F
import hashlib
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
STAKE = 620_000
PER_SOL = 60


def proceeds(bps, convention):
    ratio = F(bps, 10_000)
    gross = STAKE / (1 + ratio) if convention == "added" else STAKE * (1 - ratio)
    amount = int(gross * F(1007, 1000) * (1 - ratio))
    numerator = STAKE * 1007 * (10_000 - bps)
    expected = (numerator // (1000 * (10_000 + bps)) if convention == "added"
                else numerator * (10_000 - bps) // 100_000_000_000)
    assert amount == expected
    return amount


def comparison():
    fee = lambda points: STAKE * points // 10_000
    assert STAKE % 10_000 == 0
    discount = fee(6+2) - fee(3+1)
    assert discount == 248 == fee(3+1)
    cases = []
    for lamports in (5000, 21000, 50000):
        network = 2 * lamports * PER_SOL // 1000
        assert network == F(2 * lamports, 1_000_000_000) * PER_SOL * 1_000_000
        for name in ("added", "withheld"):
            changes = [proceeds(b, name) - STAKE - network for b in range(31)]
            assert all(a >= b for a,b in zip(changes, changes[1:]))
            last = max((i for i,v in enumerate(changes) if v > 0), default=None)
            assert all((v > 0) == (last is not None and i <= last) for i,v in enumerate(changes))
            cases.append(dict(fee_lamports_per_leg=lamports, entry=name,
                              network=network, first_passing_net_sale=STAKE + network + 1,
                              last_passing_bps_in_grid=last,
                              net_by_bps={str(i): changes[i] for i in (0,14,15,25,30)}))
    assert cases[0]["net_by_bps"]["30"] == 5 and cases[1]["net_by_bps"]["30"] == -1
    assert cases[2]["net_by_bps"]["30"] == -1915
    assert cases[0]["network"] - discount == 352
    return dict(units="microdollars unless labeled", scope="invented scenarios, no fills",
                files={p:hashlib.sha256((HERE/p).read_bytes()).hexdigest()
                       for p in ("Scope.md","check.py")},
                principal=STAKE, SOL_USD=PER_SOL, chart_move_bps=70,
                rates_tested_per_case=31,
                paper=dict(taker_maker_full=fee(8), taker_maker_halved=fee(4),
                           taker_taker_full=fee(12), taker_taker_halved=fee(6)),
                one_negative_maker_fee_at_0_001_percent_nanodollars=STAKE*1000//100000,
                scenarios=cases)


if __name__ == "__main__":
    if not __debug__ or sys.version_info[:2] != (3, 12):
        raise SystemExit("Use Python 3.12 with checks enabled.")
    payload = (json.dumps(comparison(), sort_keys=True, indent=2)+"\n").encode()
    path = HERE / "Checks.json"
    if sys.argv[1:] == ["--save"]:
        with path.open("xb") as f:
            f.write(payload)
    assert path.read_bytes() == payload
    print("186 modeled comparisons checked", hashlib.sha256(payload).hexdigest())
