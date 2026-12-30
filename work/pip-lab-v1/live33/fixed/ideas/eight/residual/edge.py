"""Static source guards and exact unit conversion. No staged code is executed."""
from decimal import Decimal as D, ROUND_CEILING, localcontext
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGE = HERE.parents[3] / "operator" / "trial02"
PROFILE_SHA = "7edaa070d8450153d84413cd17c52f6e49037fece18aad34edca8957a3cbcabe"


def check():
    profile_raw = (HERE / "Profile.json").read_bytes()
    assert sha256(profile_raw).hexdigest() == PROFILE_SHA
    profile = json.loads(profile_raw)
    sizing_raw = (HERE.parents[1] / "next/residual/Sizing.json").read_bytes()
    assert sha256(sizing_raw).hexdigest() == profile["prior_sha256"]
    sizing = json.loads(sizing_raw)
    files = ("live/admission.py", "agents/proof.py", "data/entry_quotes.py", "data/route_preview.py")
    text = {f: (STAGE/f).read_bytes() for f in files}
    hashes = {f: sha256(raw).hexdigest() for f, raw in text.items()}
    for name in ("agents/proof.py", "data/entry_quotes.py"):
        assert hashes[name] == profile["staged_sha256"][name]
    a, proof, reader, pricing = (text[k].decode().splitlines() for k in files)
    assert "number(usdc, .995, 1.005)" in a[163] and "number(usdc, .995, 1.005)" in pricing[56]
    assert "limits.min_entry * MICRO / min(D(1), rate)" in a[183] and "ROUND_CEILING" in a[184]
    assert "principal = D(order.raw) / MICRO" in a[382] and "principal * rate >= limits.min_entry" in a[383]
    assert "debit = principal * max(D(1), rate)" in a[384]
    assert "Decimal(str(plan.amount)) * 1_000_000" in reader[390]
    assert "1_000_000 != c.entry_quote_raw" in proof[73] and "max(par, rate)" in proof[96]
    micro = D(a[24].split("=")[1].split(",")[0].strip())
    assert micro == 1000000
    with localcontext(prec=96):
        rate = D(".995")
        minimum = D(sizing["min_max_raw"][0]) / micro
        raw = profile["plans"][0][1]
        assert raw == 400000 and raw in profile["nominal_precision_pass_raw"]
        floor = int((minimum * micro / min(D(1), rate)).to_integral_value(rounding=ROUND_CEILING))
        def usd(units):
            return D(units) / micro * rate
        debit = D(raw) / micro * max(D(1), rate)
        assert usd(raw) == D(".398") < minimum == debit
        assert usd(floor-1) < minimum <= usd(floor) and floor != raw
        return {"profile_sha256": PROFILE_SHA, "staged_sha256": hashes,
                "minimum_usd": str(minimum), "usd_per_usdc": str(rate),
                "nominal_raw": raw, "marked_usd": str(usd(raw)), "debit_usd": str(debit),
                "nominal_meets_usd_minimum": False, "minimum_mathematical_raw": floor,
                "one_atom_below_usd": str(usd(floor-1)), "boundary_usd": str(usd(floor)),
                "original_size_matches_boundary": False}


if __name__ == "__main__":
    result = check()
    if result != json.loads((HERE / "Edge.json").read_bytes()):
        raise SystemExit("Source or unit boundary changed")
    print("PASS", result["marked_usd"], result["minimum_mathematical_raw"])
