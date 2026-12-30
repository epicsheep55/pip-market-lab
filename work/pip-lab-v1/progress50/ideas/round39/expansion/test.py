"""Invented cases only. No ledgers or market prices are read."""
from fractions import Fraction as F
from pathlib import Path
from runpy import run_path


api = run_path(str(Path(__file__).with_name("eligibility.py")))
describe, aggregate = api["describe"], api["aggregate"]
names = api["COINS"]
empty = {n: ("close", "") for n in names}


def sample(**changes):
    return describe("BTC", {**empty, **changes})


if __name__ == "__main__":
    none = sample()
    sole = sample(BTC=("ok", ".50"))
    all_ok = describe("BTC", {n: ("ok", ".01") for n in names})
    positive = sample(BTC=("open", ""), ETH=("ok", ".06"))
    zero = sample(ETH=("ok", "-.02"), SOL=("ok", ".02"))
    negative = sample(ETH=("ok", "-.02"), SOL=("ok", "-.02"), TAO=("ok", "-.02"))
    records = [none, sole, all_ok, positive, zero, negative]
    total, bins = aggregate({}, records)
    assert none["size"] == 0 and none["category"] == "failed_without_peers" and none["failed_mean"] is None
    assert sole["size"] == 1 and sole["category"] == "sole" and sole["failed_mean"] is None
    assert all_ok["size"] == 7 and all_ok["peers"] == 6 and all_ok["category"] == "comparable"
    assert [r["dates"] for r in bins] == [1, 2, 1, 1, 0, 0, 0, 1]
    assert total["failed_with_peers"] == 3 and total["eligible_peer_slots_when_failed"] == 6
    assert total["above_cash"] == total["equal_cash"] == total["below_cash"] == 1
    assert F(total["exact_mean_num"], total["exact_mean_den"]) == F(1, 75)
    assert aggregate({}, [sole, all_ok, none])[0]["failed_peer_mean_usd"] == ""
    for invalid in (sample(ETH=("missing", ""), SOL=("ok", ".06")),
                    sample(SOL=("unresolved", ""), ETH=("ok", ".05")),
                    describe("BTC", {n: empty[n] for n in names[:-1]})):
        withheld, histogram = aggregate({}, [positive, invalid])
        assert invalid["category"] == "withheld" and invalid["size"] is None
        assert withheld["withheld"] == 1 and withheld["failed_peer_mean_usd"] == ""
        assert sum(b["dates"] for b in histogram) == 1
    print("8 eligibility checks and 3 incomplete sets passed")
