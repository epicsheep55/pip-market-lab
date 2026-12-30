"""PIP-69. Reprice only the two storage deposits in one archived PIP-64 case."""
from datetime import UTC, datetime
from decimal import Decimal, ROUND_CEILING
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parent.parent
PINS = {
    "controls/amounts.json": "5f71541bbdfc109b77c5438546d73939980e47714c2ed601c1bab8d6d0039723",
    "pump_trial/Plan.md": "b9ee4bc66ad4e20dfd16136130da38894fc7a4028b0b2d1fe5e0af1d61ffa9d2",
    "pump_trial/Marks.json": "01104dedcdd7c58fe979fce64cd136838dca7d44ad5489f7cf6a2c830a821f49",
    "pump_trial/Replay.json": "d3c9388f5bec702928248188001385fa1f6453d53e192e214ef40b53b638a93a",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def price(lamports, cents):
    # Integer ceiling in millionths of USD, checked separately with Decimal.
    amount = (lamports * cents + 99_999) // 100_000
    exact = Decimal(lamports) / 1_000_000_000 * (Decimal(cents) / 100) * 1_000_000
    require(amount == exact.to_integral_value(rounding=ROUND_CEILING), "rounding")
    return amount


def compare():
    inputs = {}
    for name, checksum in PINS.items():
        raw = (LAB / name).read_bytes()
        require(sha256(raw).hexdigest() == checksum, f"input changed: {name}")
        if name.endswith(".json"):
            inputs[name] = json.loads(raw)
    observed = inputs["controls/amounts.json"]
    stamp = datetime.fromtimestamp(int(observed["observed_at"]), UTC).isoformat()
    require(observed["verified"] and observed["slots"] == [486746230] * 2, "snapshot")
    require(stamp == "2026-12-27T21:26:51+00:00", "observation date")
    require(observed["rate"] == 2575 and
            observed["rent"] == [2575 * (128 + n) for n in (0, 165, 170)], "observed balances")
    marks = inputs["pump_trial/Marks.json"]["marks"]
    buy, sell = (Decimal(marks[k]["price"]) * 100 for k in ("buy", "sell"))
    require((buy, sell) == (10528, 10525), "conversion marks")
    opening, closing = price(50_000, int(buy)), price(50_000, int(sell))
    scenarios = inputs["pump_trial/Replay.json"]["results"]["scenarios"]
    original, = (s["single"] for s in scenarios if s["case"] == "standard"
                 and s["input"] == 620_000 and s["accounts"] == "target_bridge")
    basis = original["returned"] - 620_000 - opening - closing
    require((basis, original["economic"], original["fees"]) == (274898, 274898, 10527), "PIP-64")
    cases = {}
    for label, rate in [("Oct15_historical", 5080), ("Dec_costs_at_Oct_prices", 2575)]:
        reserves = [rate * (128 + n) for n in (165, 170)]
        deposits = [price(amount, int(buy)) for amount in reserves]
        locked = sum(deposits)
        needed = 620_000 + locked + 2 * opening
        cases[label] = {
            "lamports_per_byte": rate, "lamports_165_170": reserves,
            "deposits_165_170": deposits, "locked": locked, "required": needed,
            "room": 800_000 - needed, "fits_replay_cap": needed <= 800_000,
            "spendable_if_forced": basis - locked,
        }
    oct_case, dec_case = cases.values()
    require((dec_case["locked"], dec_case["required"], dec_case["spendable_if_forced"])
            == (original["locked"], original["reserve"], original["spendable"]), "replay disagreement")
    change = oct_case["spendable_if_forced"] - original["spendable"]
    require(change == dec_case["locked"] - oct_case["locked"] == -155862, "difference")
    require(oct_case["room"] == -146609 and dec_case["room"] == 9253, "limit comparison")
    return {
        "scope": "PIP-69 fixed-price sensitivity. No trade. Monetary amounts in micro-USD unless marked.",
        "snapshot_utc": stamp, "input_sha256": PINS,
        "check_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "ticket": 620000, "limit": 800000, "sale_before_network": original["returned"],
        "network_reserved": 2 * opening, "network_for_proceeds": opening + closing,
        "before_deposits": basis, "cases": cases, "oct_minus_dec_spendable": change,
    }


if __name__ == "__main__":
    require(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, "Use Python 3.12 -B")
    result = compare()
    out = HERE / "Sensitivity.json"
    if sys.argv[1:] == ["--record"]:
        with out.open("x", encoding="utf-8", newline="\n") as file:
            json.dump(result, file, indent=2)
            file.write("\n")
    else:
        require(len(sys.argv) == 1 and json.loads(out.read_bytes()) == result, "receipt mismatch")
    print(json.dumps(result["cases"], indent=2))
