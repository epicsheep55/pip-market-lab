"""Read two pinned quote objects only. Descriptive size bounds, no cash outcome."""
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[4] / "operator/paper"
ENTRY = "eafc7dce88e505e5bc7503057a352386628a2a67bfddb410e6d5f6d6efee2379"
EXIT = "a94c20ba2455fbcea1c0f61c93f4fa26ff6723cd0d98c7d2202abd0670ecb0ee"
RECEIPT = "2026-12-30T17:53:06.283775400Z"
STEP = 1_000_000


def snapshot(name, digest):
    raw = (BASE / (name+".json")).read_bytes()
    assert sha256(raw).hexdigest() == digest
    if name == "Exit":
        assert raw.count(RECEIPT.encode("ascii")) == 1
    anchor = b'"quotes": '
    assert raw.count(anchor) == 1
    data, _ = json.JSONDecoder(parse_float=Decimal).raw_decode(raw.split(anchor, 1)[1].decode("utf8"))
    assert len(data) == 21
    assert all(type(r[k]) is int and 0 < r[k] <= 10**9 for r in data.values() for k in ("as","bs"))
    return data


def supported(q, bid_size):
    return type(bid_size) is int and 0 < bid_size <= 10**9 and 0 < q <= bid_size*STEP


def run():
    a, b = snapshot("Entry", ENTRY), snapshot("Exit", EXIT)
    assert set(a) == set(b)
    buy, sell = a["AAPL"], b["AAPL"]
    assert (buy["as"], buy["bs"], sell["as"], sell["bs"]) == (40, 40, 40, 40)
    assert all(r["ax"] == r["bx"] == "V" for r in (buy, sell))
    assert buy["t"] < sell["t"] < RECEIPT
    ask = Fraction(buy["ap"])
    quantities = {}
    for gross in (3900, 1):
        target = gross / ask
        quantity = min(buy["as"]*STEP, target*STEP//1)
        assert quantity <= target*STEP < quantity+1
        units = (quantity+STEP-1)//STEP
        assert supported(quantity, sell["bs"]) and supported(quantity, units)
        assert not supported(quantity, units-1)
        quantities[str(gross)] = dict(microshares=quantity, required_bid_units=units,
                                      bid_size_sufficient=True, one_unit_short_sufficient=False)
    q = quantities["3900"]["microshares"]
    short = quantities["3900"]["required_bid_units"]-1
    assert q == 11_468_564 and short == 11 and supported(q, short*100)
    assert min(short*STEP, 3900*STEP//ask) == 11*STEP < q
    exact_one = 1/ask
    small = quantities["1"]["microshares"]
    assert small == 2940 and small*ask < STEP < (small+1)*ask
    assert exact_one < min(buy["as"], sell["bs"])
    assert 8*Fraction(1, 10) == Fraction(80, 100) < 1
    return dict(raw_sizes_checked=2*(len(a)+len(b)), symbol="AAPL", receipt_utc=RECEIPT,
                entry_ask_units=buy["as"], exit_bid_units=sell["bs"], gross_bounds=quantities,
                exact_one_dollar_shares=str(exact_one), floored_one_meets_minimum=False,
                baseline_8_blocked=True, fractional_execution_verified=False,
                synthetic_short_bid=short, synthetic_lot_multiplier_false_pass=True,
                descriptive_only=True, orders=0)


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
