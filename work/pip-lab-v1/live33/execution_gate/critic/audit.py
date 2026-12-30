"""PIP-332. Read-only arithmetic challenge to the mandatory reference cost veto.

All dollar quantities are integer millionths. For one common positive rational
price p/q per raw token, let I be principal, B nominal bought, X buy minimum,
S nominal resale of exactly X, Y resale minimum. Nonnegative losses imply

    q*Y <= q*S <= p*X <= p*B <= q*I.

Thus any clearance requires 20*(I - 2*g) >= 19*I, or I >= 40*g. A bound
conversion mark can only lower proceeds or raise debit relative to par.
This is an inequality proof, independent of how the two thresholds round.
No quoted threshold is a settlement receipt.
"""
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]/"operator/trial01"
PINS = {
    "agents/proof.py":"74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
    "agents/risk.py":"71896e665a3c56ad2041e4660cf2f9c9a3b78d2a449cd0d8f53035d0b15d7dee",
    "agents/trade.py":"c15791f391a7998c796821523f381e0201c3b1361f05963ed600a21131c3298e",
    "core/models.py":"b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a",
    "core/voting_engine.py":"73ef1fc0ed406bc431dd96e211108bf8aa43f1e5782c311b58c007c7897e6470",
    "data/entry_quotes.py":"2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
}


def pins():
    source = {}
    for file,digest in PINS.items():
        raw = (ROOT/file).read_bytes()
        assert sha256(raw).hexdigest() == digest, file
        source[file] = raw.decode("utf-8")
    assert 'VETOES = frozenset({"RUG_GUARD", "MACRO_CHIEF"})' in source["core/models.py"]
    assert 'GAS_USD = 0.02' in source["core/models.py"]
    assert "and not vetoes" in source["core/voting_engine.py"]
    assert "if issue := route_risk(c, ctx.plan, ctx.now)" in source["agents/risk.py"]
    assert 'gas = GAS_USD if calm else round(GAS_USD + .01, 2)' in source["agents/trade.py"]
    assert 'and not book.get("reference_only")' in source["agents/trade.py"]
    assert 'fees = 2 * Decimal(str(p.gas_usd)) * 1_000_000' in source["agents/proof.py"]
    assert 'net < debit * Decimal(".95")' in source["agents/proof.py"]
    assert '_SLIP = 74' in source["data/entry_quotes.py"]
    assert 'not 0 <= bps <= 75' in source["data/entry_quotes.py"]


def required(i,g):
    return (19*i+19)//20 + 2*g


def clear(i,y,g,rate=Fraction(1)):
    return 20*(y*min(1,rate)-2*g) >= 19*i*max(1,rate)


def threshold(out,bps,up=False):
    raw = out*(10_000-bps)
    value = (raw+(9999 if up else 0))//10_000
    assert 0 <= bps <= 75 and 0 < value <= out < 2**64
    assert abs(10_000*value-raw) < 10_000 and 10_000*value >= 9925*out
    return value


def common(i,bps):
    # One micro dollar buys two raw tokens. No extra loss before the minima.
    b = 2*i
    x = threshold(b,bps)
    s = x//2
    y = threshold(s,bps)
    assert 2*y <= 2*s <= x <= b == 2*i
    return x,s,y


def check():
    pins()
    i,control = 500000,820000
    calm,other = 20000,30000
    assert required(i,calm) == 515000 and required(i,other) == 535000
    for g in (calm,other):
        assert not clear(i,i,g)
        assert clear(40*g,40*g,g) and not clear(40*g-1,40*g-1,g)
        assert clear(i,required(i,g),g) and not clear(i,required(i,g)-1,g)
        for rate in (Fraction(995,1000),Fraction(1),Fraction(1005,1000)):
            assert not clear(i,i,g,rate)
    assert common(i,0) == (1000000,500000,500000)
    assert common(i,74) == (992600,496300,492627)
    assert clear(i,i,12500) and not clear(i,i,12501)

    # $0.82 is a gate control. The 10% equity check alone needs at least $8.20.
    assert control*10 == 8200000 > 8000000
    assert required(control,calm) == 819000 and not clear(control,control,other)
    examples = {str(b):common(control,b) for b in (0,6,7,74)}
    assert [v[2] for v in examples.values()] == [820000,819016,818852,807908]
    assert clear(control,examples["6"][2],calm)
    _,nominal,minimum = examples["7"]
    assert clear(control,nominal,calm) and not clear(control,minimum,calm)
    # Even a perfect buy cannot offset a sale reporting 74 bps at this price.
    assert threshold(control,74,True) == 813932 < required(control,calm)

    # Two distinct spots, each with zero nominal execution loss at its own time.
    x = threshold(2*i,74)
    sale_nominal = 518840
    y = threshold(sale_nominal,74)
    ratio = Fraction(sale_nominal,x)/Fraction(1,2)
    assert ratio == Fraction(3706,3545) > 1 and y == 515000 and clear(i,y,calm)
    assert threshold(518839,74) == 514999 and threshold(518839,74,True) == 515000
    assert threshold(518838,74,True) == 514999
    assert threshold(515000,74) == 511189 and not clear(i,511189,calm)
    return dict(source_pins=len(PINS),common_spot_50_clear=False,
                reference_fee_per_leg=[calm,other],required_50=[515000,535000],
                ideal_50_per_leg_fee_ceiling=12500,
                control_82_required=819000,control_82_by_reported_bps=examples,
                control_fields=["buy_minimum","sale_nominal","sale_minimum"],
                asynchronous_50=dict(buy_minimum=x,sale_nominal=sale_nominal,
                                    sale_minimum=y,spot_ratio=str(ratio)),
                limit="Reference estimates only. No funded gas cap, fill, rent or full ballot inferred.",
                real_observations=0,approval_granted=False)


if __name__ == "__main__":
    print(json.dumps(check(),sort_keys=True))
