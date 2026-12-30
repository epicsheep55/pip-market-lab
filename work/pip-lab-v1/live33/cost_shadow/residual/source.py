"""Read-only comparison of the staged public Python sources to Sources.json."""
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1] / "operator" / "trial01"
RANGES = {
    "agents/common.py": "34-39",
    "agents/proof.py": "74-80,89-100",
    "agents/trade.py": "25-26,40-48,59-74",
    "core/models.py": "18-21,153-157",
    "core/limits.py": "13-16,45-50",
    "data/cost_preview.py": "16-37",
    "data/entry_quotes.py": "373-379,388-393,406-428",
    "data/feeds.py": "742-754,757-782,984-1010,1026-1046,1624-1628",
    "live/admission.py": "21-25,163-169,383-398",
    "live/book.py": "392,438",
    "live/exchange.py": "23,34-70,73-91",
    "live/preflight.py": "30-34,207-209,298-303,309-314",
    "live/session.py": "253-254,262,283-290,324-325,332",
    "live/tokens.py": "29-32,53-55",
    "live/watch.py": "47-50,61-66,80-85",
}


def report():
    # Read code as text only. No application imports, prices or orders.
    digests, lines = {}, {}
    for name, segments in RANGES.items():
        data = (BASE / name).read_bytes()
        digests[name] = {"lines": segments, "sha256": sha256(data).hexdigest()}
        lines[name] = data.decode("utf-8").splitlines()

    def value(file, line, key):
        left, _, right = lines[file][line-1].partition("=")
        if left.strip() != key:
            raise ValueError((file, line, key))
        return D(right.strip())

    micro, lamports = map(D, lines["live/admission.py"][24].split("=")[1].split(","))
    fee = value("live/preflight.py", 32, "FEE_CAP")
    rent = value("live/preflight.py", 33, "RENT_CAP")
    reserve = value("live/preflight.py", 34, "GAS_RESERVE")
    fixed = value("core/models.py", 19, "GAS_USD")
    if ("round(GAS_USD + .01, 2)" not in lines["agents/trade.py"][42]
            or 'Decimal("0.00005")' not in lines["agents/trade.py"][45]
            or "2 * Decimal(str(p.gas_usd))" not in lines["agents/proof.py"][98]
            or fee / lamports != D("0.00005") or micro != 10**6):
        raise ValueError("Source unit references changed")
    nominal = D(".50")
    return {
        "source_root": "live33/operator/trial01", "staged_files": digests,
        "nominal_half_usdc_raw": int(micro * nominal),
        "fee_cap_sol_per_leg": str(fee / lamports),
        "rent_cap_sol": str(rent / lamports), "reserve_sol": str(reserve / lamports),
        "fixed_gas_only_at_par": [
            {"per_leg_usd": str(g), "two_legs_usd": str(g*2),
             "pct_of_nominal": str(g*2*100 / nominal)} for g in (fixed, fixed + D(".01"))],
    }


if __name__ == "__main__":
    result = report()
    if result != json.loads((HERE / "Sources.json").read_text(encoding="ascii")):
        raise SystemExit("Source or unit evidence changed")
    print("PASS", len(RANGES), "staged source hashes and fixed unit checks")
