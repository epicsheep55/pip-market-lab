"""Closed slot 1 only. Read the frozen observations and source as data."""
from decimal import Decimal as D, localcontext
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
PINS = {
    "operator/sixty/one/Detail.json": "6cf05fc64f57f426b1080a0ddfeaa5ca46f50286b21d3491f20423766d3f2c6f",
    "operator/sixty/one/Round1.json": "be11e18622cfcf42fefe2402c854b4b531d63672cf15fbb46a87b1f9c2bed811",
    "routing/exit4/Result.json": "5533232ab860b3da26e3a5bc5526120818de3442990ee7ef2b9e48cd20649969",
    "operator/sixty/v4.py": "c649862aeb6ae6d13737f9af40f22fbd14a40ae953da05776a1c734758d9387f",
    "routing/sixty/dispatcher.py": "8b141236ab377837b889ec6fa33dc4e2fa0769598ba6f10b3bef63ec1fd1b83d",
    "operator/trial03/live/admission.py": "c6e65e06425a792cb4315f7a3ccafe2fad88067b3f2ded445ea864de45ec59ea",
    "operator/trial03/agents/proof.py": "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
    "operator/trial03/core/models.py": "b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a",
}


def read(name):
    raw = (BASE / name).read_bytes()
    if sha256(raw).hexdigest() != PINS[name]:
        raise ValueError(name)
    text = raw.decode("utf-8-sig")
    return json.loads(text) if name.endswith(".json") else text


def check():
    files = {name: read(name) for name in PINS}
    detail = files["operator/sixty/one/Detail.json"]
    cycle, = [x for x in files["operator/sixty/one/Round1.json"]["cycles"] if x["position"] == 1]
    row, = [x for x in cycle["rows"] if x["slot"] == 1]
    receipt, = [x for x in detail["details"] if x["position"] == x["slot"] == 1]
    original = files["routing/exit4/Result.json"]
    assert row["attempt"]["event"] == "sale_refused"
    assert row["attempt"]["reason"] == original["observation"]["reason"] == "exit_response"
    assert receipt["measures"] is None and receipt["fresh_all"] is False
    assert receipt["dispatches"] == 2
    assert "MAX_SLIPPAGE_PCT = 1.0" in files["operator/trial03/core/models.py"]
    assert 'if net < debit * Decimal(".95"):' in files["operator/trial03/agents/proof.py"]
    for code in ("clock", "third_asset", "detour"):
        assert original["examples"][code]["label"] == "exit_response"
    a, ao, am = receipt["amounts"]["entry"]
    b, bo, bm = receipt["amounts"]["sale"]
    assert a == row["amount"] == 600000 and b == am == receipt["entry_minimum"] == 614086023
    assert [a,b] == original["observation"]["requested_inputs"]
    assert receipt["entry_bps"] == receipt["sale_bps"] == 74
    for quoted, minimum in ((ao,am), (bo,bm)):
        assert minimum <= quoted and minimum * 10000 >= quoted * 9925
        assert abs(minimum*10000 - quoted*9926) < 10000
    with localcontext(prec=96):
        rate, price = D(receipt["usdc_usd"]), D(receipt["price"])
        scale = D(10) ** receipt["decimals"]
        buy = a * rate * scale / (1000000 * price)
        sell = b * price * 1000000 / (scale * rate)
        assert buy * D(".97") <= am <= ao <= buy * D("1.03")
        assert bm < sell * D(".97") <= bo <= sell * D("1.03")
        bound = bm * min(rate, D(1))
        debit = a * max(rate, D(1))
        threshold = debit * D(".95")
        impact = D(receipt["impact"]["sale"])
        assert impact > 1 and D(receipt["impact"]["entry"]) <= 1
        assert threshold == 570000 and threshold - bm == 812
        assert bound < bm < threshold < bo
        # Independent exact-rational comparisons, with no float or rounding.
        assert 20*bm < 19*a and 20*bo >= 19*a
        assert 100*bm*Fraction(rate)*int(scale) < 97*b*Fraction(price)*1000000
        assert Fraction(receipt["impact"]["sale"]) > 1
        return dict(position=1, slot=1, event="sale_refused", first_reason="exit_response",
                    reported_bps=[74,74], sale_atoms=b, nominal_micro_usdc=bo,
                    minimum_micro_usdc=bm, sale_impact_pct=str(impact), impact_limit_pct=1,
                    impact_hold=True, minimum_band_hold=True,
                    minimum_95pct_hold=True, par_floor_micro_usdc=int(threshold),
                    shortfall_at_par_micro_usdc=int(threshold-bm),
                    protected_ceiling_before_costs_micro_usd=str(bound),
                    minimum_band_floor_micro_usdc_6dp=str((sell*D(".97")).quantize(D(".000001"))),
                    remaining_mapped_cases=["invalid quote clock", "unsupported intermediate asset"],
                    trigger_resolved=False, pair_credit=0)


if __name__ == "__main__":
    result = check()
    frozen = json.loads((HERE / "Result.json").read_text(encoding="utf-8"))
    if result != frozen:
        raise ValueError("Changed finding")
    print(json.dumps(result, sort_keys=True))
