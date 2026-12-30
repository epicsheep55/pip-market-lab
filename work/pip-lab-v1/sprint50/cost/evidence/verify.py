"""Offline reconstruction from public research records. Write once with --freeze."""
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
OUT = HERE / "Checklist.json"


def check(condition, label):
    if not condition:
        raise ValueError(label)


def reconstruct():
    check(sys.version_info[:2] == (3, 12), "requires Python 3.12")
    links = re.findall(r"\]\(([^)#]+)(?:#[^)]+)?\)", (HERE / "Review.md").read_text(encoding="utf-8"))
    sources = {}
    for link in links:
        if link == OUT.name:
            continue
        path = (HERE / link).resolve()
        check(path.is_relative_to(LAB) and path.is_file(), link)
        sources[path.relative_to(LAB).as_posix()] = path.read_bytes()
    def read(part):
        return next(raw for key, raw in sources.items() if key.endswith("/" + part))
    rents = json.loads(read("Rents.json"))["records"]
    observations = json.loads(read("amounts.json"))
    rates = json.loads(read("Prices.json"))
    amounts = {str(row["size"]): row["lamports"] for row in rents}
    check(observations["verified"] is True and observations["status"] == 200, "earlier rent receipt")
    check(amounts == {"165": 754475, "170": 767350}, "later rent receipt")
    check(observations["rent"][1:] == list(amounts.values()), "rent mismatch")
    check(all((int(size) + 128) * observations["rate"] == value for size, value in amounts.items()),
          "rent calculation")
    stamp = lambda record: datetime.strptime(record["received"], "%Y-%m-%d %H:%M:%S UTC")
    check(all((stamp(row) - stamp(rates)).total_seconds() == 19 for row in rents), "price times")
    preflight = read("preflight.py").decode("utf-8")
    def constant(name):
        return int(re.search(r"^" + name + r" = ([0-9_]+)", preflight, re.M)[1])
    ceiling = constant("FEE_CAP")
    priority = (constant("CU_LIMIT") * constant("CU_PRICE") + 999999) // 1000000
    check((ceiling, priority) == (50000, 16000), "network figures")
    check(b"5,000-lamport base" in read("fee_message_check/Review.md"), "base assumption")
    check(b"569,188" in read("sixty/Report.md") and b"600,000" in read("sixty/Report.md"), "closed reply")
    check(b"zero usable pairs" in read("study/Report.md"), "reference outcome")
    step = read("MarketStep.md").decode("utf-8")
    check(b"500,000" in read("fee_room/Note.md") and all(value in step for value in
          ("47.5¢", "62¢ cap", "74 basis points", "40¢, 60¢ and 80¢")), "milestone")
    check(b"equity / 10" in read("admission.py") and b'net_exit > cost * D(".85")' in read("admission.py"),
          "native checks")
    check("2¢ per leg when calm and 3¢ otherwise" in read("fee/Review.md").decode("utf-8"), "allowances")
    check(600000 * 95 // 100 - 569188 == 812, "zero fee disproof")
    def leg():
        return {key: None for key in ("base_network", "priority", "nonrefundable_setup", "other",
                                       "held_deposit", "components_already_included", "independent_receipt")}
    def pending():
        return dict(same_profile_verified_pair=None, exact_lot=None,
                    bound_sol_and_usdc_prices=None, rates_and_quote_times=None,
                    destination_and_bridge_sizes_and_reuse=None, sizing_reserve=None,
                    entry=leg(), exit=leg(), independently_verified_total_entry_debit=None,
                    independently_verified_minimum_recovery=None, spendable_result=None,
                    actual_refund=None, refund_credited=0, later_same_lot_sale=None)
    return dict(study="PIP-612", as_of_utc_date="2026-12-30", status="incomplete",
                null_meaning="No matched evidence. An explicit zero requires independent support.",
                requirements=["Use original anonymous same-attempt evidence and exact guaranteed reverse lot.",
                              "Retain amount, unit, conversion, source time and inclusion status for each cost.",
                              "Never combine fee scenarios or count embedded charges twice.",
                              "Keep held capital, paid expenses and allocation reserves separate."],
                profiles={
                    "PIP-332": dict(input_micro_usdc=500000, order_bps=74, entry_cap_usd="0.62",
                                   recovery_before_rent_usd_at_par="0.475", missing=pending()),
                    "BALANCE_8": dict(equity_usd="8.00", target_usd=["0.40", "0.60", "0.80"],
                                      cap_usd="0.80", recovery_fraction_before_rent="0.95",
                                      opening_exit_value_strictly_above_cost_fraction="0.85", missing=pending())},
                historical_only=dict(minimum_balance_lamports_by_bytes=amounts, rent_utc=rents[0]["received"],
                                     price_utc=rates["received"], sol_usd=rates["sol"]["price"],
                                     usdc_usd=rates["usdc"]["price"],
                                     rejected_60c_shortfall_micro_usdc_at_par_before_fees=600000 * 95 // 100 - 569188),
                alternative_estimates_per_leg=dict(reference_usd=["0.02", "0.03"], ceiling_lamports=ceiling,
                                                    conditional_lamports=dict(base=5000, priority=priority,
                                                                              total=5000 + priority)),
                sha256_relative_to_lab={k: hashlib.sha256(v).hexdigest() for k, v in sorted(sources.items())})


if __name__ == "__main__":
    data = reconstruct()
    raw = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode()
    if sys.argv[1:] == ["--freeze"]:
        with OUT.open("xb") as stream:
            stream.write(raw)
    else:
        check(len(sys.argv) == 1, "unexpected option")
    check(OUT.read_bytes() == raw, "checklist or sources differ")
    print("Verified", len(data["sha256_relative_to_lab"]), "sources and two incomplete profiles")
