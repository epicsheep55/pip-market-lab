"""Recalculate the synthetic economic examples from decimal prices only."""
from decimal import Decimal as D, ROUND_CEILING
from hashlib import sha256
from pathlib import Path
import json
import sys


def verify(condition, case):
    if not condition:
        raise ValueError(case)


verify(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, "use Python 3.12 -B")
data = Path(__file__).with_name("Proof.json").read_bytes()
verify(sha256(data).hexdigest() == "89fb07801d20e49e7c6bfaf7e336aa1b34fc68553bb800381d74659fc21eb34b",
       "changed evidence")
proof = json.loads(data)
fields = ("gross", "exit_charge", "cash", "marked", "idle", "event", "vs_idle", "vs_starting_cash")
quantity = D(400000) * 995 // 60
for name, row in proof["accounts"].items():
    price, mark = map(D, (row["sale"], row["final_close"]))
    gross = quantity * price * D(".000995") // 1
    fee = (price * 21).to_integral_value(rounding=ROUND_CEILING)
    cash = 7_000_000 + gross
    final = cash + 9958 * mark // 1
    idle = 7_400_000 + 10000 * mark // 1
    calculated = (gross, fee, cash, final, idle, gross - 401260 - fee, final - idle, final - 8000000)
    verify(calculated == tuple(row[h] for h in fields), name)
for name, fee in (("standard", 21_000), ("stress", 50_000), ("ceiling", 50_000)):
    starts = range(10_000_000, 1_199_999, -2 * fee)
    verify(len(starts) == proof["gas"][name]["max_sales"], name)
    verify(starts[-1] == proof["gas"][name]["before_last"], name)
for price, expected in (("51.84126", (True, True)), ("51.84127", (False, True)),
                        ("52.10", (False, True))):
    gross = quantity * D(price) * D(".000995") // 1
    std = (21 * D(price)).to_integral_value(rounding=ROUND_CEILING)
    raised = (50 * D(price)).to_integral_value(rounding=ROUND_CEILING)
    verify((gross - std <= 341071, gross - raised <= 342550) == expected, price)
print("Decimal examples, native fee bounds and stop tests agree.")
