"""Independent reference arithmetic for synthetic direct-pool Order pairs."""
from fractions import Fraction as F
from hashlib import sha256
from math import ceil
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3] / "operator/trial03"
PINS = {
    "core/limits.py": "17d03d7ffde33737f6d911cc6d08f207f347e2f776547dd8c6f6d231b05c54cb",
    "core/models.py": "b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a",
    "agents/trade.py": "c15791f391a7998c796821523f381e0201c3b1361f05963ed600a21131c3298e",
    "agents/proof.py": "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
    "data/entry_quotes.py": "08cef5231b4fbbdebe6643c7142e2fea2203b3968f40559f1b5070168e072107",
    "live/admission.py": "c6e65e06425a792cb4315f7a3ccafe2fad88067b3f2ded445ea864de45ec59ea",
    "data/select_preview.py": "355f917fdd44b66b73cfe0ae8a7a100e6f8b525c90657ff5ca9410f2b6ad8c12",
}
MICRO = 1_000_000
KEEP = F(9926, 10000)
PASS = F(95, 100)
GAS = 20_000


def debit_net(amount, minimum, gas=GAS, rate=F(1)):
    return amount * max(1, rate), minimum * min(1, rate) - 2*gas


def required(amount, gas=GAS, rate=F(1)):
    debit, _ = debit_net(amount, 0, gas, rate)
    needed = ceil((PASS*debit + 2*gas) / min(F(1), rate))
    assert debit_net(amount, needed-1, gas, rate)[1] < PASS*debit <= debit_net(amount, needed, gas, rate)[1]
    return needed


def bounded(nominal, minimum, fair):
    return (0 < minimum <= nominal < 2**64 and abs(minimum - KEEP*nominal) < 1
            and 10000*minimum >= 9925*nominal and F(97,100)*fair <= minimum
            and nominal <= F(103,100)*fair)


def witness(amount, buy, tokens, sell, minimum, spot, decimals):
    # A mark in USD per token. The reverse consumes precisely the entry minimum.
    price_per_unit = F(spot) * MICRO / 10**decimals
    assert bounded(buy, tokens, amount / price_per_unit)
    assert bounded(sell, minimum, tokens * price_per_unit)
    debit, net = debit_net(amount, minimum)
    assert net >= PASS*debit and minimum > amount
    return dict(debit=debit, entry_nominal=buy, entry_min=tokens, exit_nominal=sell,
                exit_min=minimum, net=net, gross_move=str(F(sell*buy, tokens*amount)-1))


def run():
    for path, digest in PINS.items():
        assert sha256((ROOT / path).read_bytes()).hexdigest() == digest
    results = {}
    # Quiet synthetic markets with under three whale wallets. Control uses $10.
    for capital, liquidity, amount in ((8,40000,400000), (10,40000,500000), (8,60000,600000)):
        allocation = F(75,1000) if liquidity >= 50000 else F(5,100)
        assert amount == int(capital*allocation*100)*10000
        slip = round(F(100*amount, MICRO*liquidity//2) + F(1,10), 5)
        estimated = (amount-GAS)*(F(997,1000)*(1-slip/100))**2-GAS
        assert estimated < amount-2*GAS < PASS*amount
        need = required(amount)
        best_nominal = (need-1)*10000//9926+1
        assert abs(best_nominal*KEEP - need) < 1 <= need-(best_nominal-1)*KEEP
        assert 9925*best_nominal <= need*10000 and best_nominal >= need
        static_net = debit_net(amount, amount)[1]
        assert static_net < PASS*amount
        assert required(amount, 30000) == need+20000
        assert all(required(amount, rate=rate) > need for rate in (F(995,1000), F(1005,1000)))
        # Strictly hypothetical 0.5 cent network charges per leg, no AMM costs.
        flat_return = int(int(amount*KEEP)*KEEP)
        assert debit_net(amount, flat_return, 5000)[1] >= PASS*amount
        results[str(amount//10000)] = dict(required=need, static_net=static_net,
            static_shortfall=need-amount, nominal_floor=best_nominal,
            continuous_move=str(F(need, amount) / KEEP**2 - 1),
            estimate_net=str(estimated), lower_gas_control=flat_return-10000)
    # The continuous bound cannot be generalized to every token granularity.
    assert F(103,100)**2 * KEEP**2 == F(1045256774884,10**12) < F(105,100)
    for key, params in {
        "40": (1,1,424360,421219,".412",0),
        "50": (515000,511189,518840,515000,"1",6),
        "60": (618000,613426,614548,610000,"1",6),
    }.items():
        results[key]["witness"] = witness(int(key)*10000, *params)
    return results
