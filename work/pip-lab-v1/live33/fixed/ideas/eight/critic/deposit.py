"""Entry only. At $60/SOL, one lamport costs 60 billionths of a dollar."""
from hashlib import sha256
import json
from pathlib import Path


def _nano(usd):
    whole, _, tail = usd.lstrip("-").partition(".")
    if len(tail) > 9:
        raise ValueError("Excess precision")
    return int(whole + tail.ljust(9, "0")) * (-1 if usd.startswith("-") else 1)


def verify():
    source = Path(__file__).resolve().parents[1] / "lead" / "Result.json"
    raw = source.read_bytes()
    if sha256(raw).hexdigest() != "0eb588894d1e931b593b71b3873a391cf76a2ef4c8556be2dbf0c3c6626b1830":
        raise AssertionError("Prespecified research record changed")
    data = json.loads(raw)
    if (data["synthetic"], data["usdc_usd"], data["sol_usd"], data["target_lamports"],
            data["entry_cap_micro"]) != (True, "1", "60", 754475, 620000):
        raise AssertionError("Wrong scenario")
    cap, limit = 620000000, 800000000
    gas = 50000 * 60
    last, room = divmod(cap - 600000000 - gas, 60)
    if (last, room, room - 60) != (283333, 20, -40):
        raise AssertionError("Unexpected lamport boundary")
    for name, principal in (("middle", 600000000), ("upper", 800000000)):
        case = data["cases"][name]
        plan, rows = case["plans"]["balance_no_pause/eight"], case["entry_comparisons"]
        if not (plan["amount_raw"] * 1000 == rows["input_raw"] * 1000 == principal
                and plan["maximum_raw"] * 1000 == limit
                and plan["gas_micro"] == rows["reference_gas_micro"] == 20000):
            raise AssertionError(name)
        # The fixed 2-cent allowance and the 50,000-lamport ceiling are separate.
        for key, charge in (("fixed_allowance_no_setup", 20000000),
                            ("sol_ceiling_no_setup", gas),
                            ("sol_ceiling_one_deposit", gas + 754475 * 60)):
            row, debit = rows[key], principal + charge
            if not (_nano(row["debit_usd"]) == debit and _nano(row["room_usd"]) == cap - debit
                    and row["research_cap_ok"] is (debit <= cap)
                    and row["balance_cap_ok"] is (debit <= limit)):
                raise AssertionError((name, key))
    return dict(maximum_deposit_lamports=last, headroom_nano_usd=room,
                next_lamport_headroom_nano_usd=room - 60,
                named_debit_nano_usd=600000000 + gas + 754475 * 60,
                fixed_60_headroom_nano_usd=cap - 600000000 - 20000000,
                balance_80_headroom_before_charges_nano_usd=limit - 800000000)


if __name__ == "__main__":
    print(verify())
