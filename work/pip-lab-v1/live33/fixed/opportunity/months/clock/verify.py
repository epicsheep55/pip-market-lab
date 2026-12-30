"""Frozen-wall and future-snapshot disproofs. Pure, synthetic and read-only."""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
FIX = runpy.run_path(str(HERE.parent / "binding/fixture.py"))
require = FIX["require"]
SECOND = FIX["PROPOSAL"].parent / "second/reference_rate.py"
THIRD = FIX["PROPOSAL"].parent / "third/reference_rate.py"
BASE = 10_000.
TICK = 100_000_000_000
HALF = 500_000_000


def exercise(path, dex_ttl=120):
    api = runpy.run_path(str(path))
    C = FIX["candidate_type"]()
    Stamp = api["Stamp"]
    def read(*, dex=.5-dex_ttl, wall=0, elapsed=HALF, price=(0, 0), mint=(0, 0)):
        candidate = C("asset", "", 1., BASE+dex, pair="pool", dex_id="pumpswap",
                      token_program="standard", mint_check="verified", mint_decimals=6,
                      quote_mint="unit")
        def header(observation):
            seconds, ns = observation
            return Stamp(BASE+seconds, TICK+ns, 1, 0.5)
        proof = api["capture"](candidate, cycle=1, slot=1000, block=1000,
                               raw_usdc=Decimal("1.001"), price_clock=header(price),
                               mint_clock=header(mint))
        value = api["reference_usdc"](candidate, proof, cycle=1, now=BASE+wall,
                                      tick_ns=TICK+elapsed)
        require(value is None or value == 1.001, "unexpected rate")
        return value is not None

    require(read() and read(wall=.5), f"{dex_ttl}-second boundary refused")
    require(read(dex=0) and read(dex=-dex_ttl, elapsed=0), "valid time refused")
    require(not read(wall=.5001, elapsed=0) and not read(dex=-dex_ttl-.1, elapsed=0),
            "wall-only expiry bypassed")
    require(read(dex=-120, elapsed=0) == (dex_ttl == 120), "ordinary and preview cutoff conflated")
    require(not read(wall=-.01) and not read(elapsed=-1), "clock reversal")
    # The later response can have the same wall time after a quarter second.
    # Both clocks remain valid as source clocks in all of these tests.
    result = dict(after_half_plus_ns=read(elapsed=HALF+1),
                  future_at_both=read(dex=.1, wall=.5))
    for name in ("price", "mint"):
        # If only the later receipt is used, this stale snapshot would pass.
        advanced = {name: (0, HALF//2)}
        require(read(**advanced), "valid independent headers refused")
        result[name+"_arrives_later"] = read(elapsed=HALF+1, **advanced)
        # DEX after one header only. It appears current by eventual proof use.
        result[name+"_after_dex"] = read(dex=.1, wall=.5, **{name: (.25, HALF//2)})
        # Matching wall and tick advances are one interval, not additive.
        require(read(wall=.5, **{name: (.25, HALF//2)}), "double-charged elapsed time")
    return result


def verify():
    require(sha256(SECOND.read_bytes()).hexdigest() ==
            "f472b47eb278954e3d4c6703f0f8c15314d8ae2a16eb05c582f7dc852559e2e0", "second revision")
    require(sha256(THIRD.read_bytes()).hexdigest() ==
            "be9b08682398f9384b8e23516e9bde22ca39cb85bab9dff3004bcaa877e3cc0e", "third revision")
    first = exercise(FIX["PROPOSAL"].parent / "first/reference_rate.py")
    old, saved = exercise(SECOND), exercise(THIRD)
    require(all(first.values()) and all(old.values()), "stagnant-wall disproof changed")
    new = exercise(FIX["PROPOSAL"], dex_ttl=90)
    require(not any(saved.values()) and not any(new.values()), "frozen wall or future DEX escaped")
    return dict(first_accepted=sum(first.values()), prior_accepted=sum(old.values()),
                third_accepted=sum(saved.values()), revised_accepted=sum(new.values()),
                at_120_seconds=True, at_120_seconds_plus_one_ns=False,
                optional_at_90_seconds=True, optional_at_90_seconds_plus_one_ns=False,
                revised_sha256=sha256(FIX["PROPOSAL"].read_bytes()).hexdigest())


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
