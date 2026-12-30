"""Verify published PIP-144 figures from Scope.md in decimal dollars only."""
from decimal import Decimal as D, ROUND_DOWN, getcontext
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
getcontext().prec = 75


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def verify():
    assert __debug__ and sys.version_info[:2] == (3, 12)
    saved = json.loads((BASE / "Checks.json").read_bytes())
    assert saved["files"] == {f:digest(BASE/f) for f in ("Scope.md","check.py")}
    ticket, micro, point = D("0.62"), D("0.000001"), D("0.0001")
    assert saved["SOL_USD"] == 60 and saved["chart_move_bps"] == 70
    assert saved["principal"] == ticket / micro and saved["rates_tested_per_case"] == 31
    assert saved["paper"] == {role+"_"+mode: ticket*point*(6+exit_bps)/den/micro
        for role, exit_bps in (("taker_maker",2),("taker_taker",6))
        for mode, den in (("full",1),("halved",2))}
    assert saved["one_negative_maker_fee_at_0_001_percent_nanodollars"] == ticket*D("0.00001")*10**9
    assert len(saved["scenarios"]) == 6
    cases = {(s["entry"],s["fee_lamports_per_leg"]):s for s in saved["scenarios"]}
    boundaries = {}
    for side in ("added", "withheld"):
        for fee in (5000, 21000, 50000):
            row = cases[side,fee]
            network = D(60)*fee*2 / 10**9
            threshold = ticket+network
            assert row["network"] == network/micro
            assert row["first_passing_net_sale"] == threshold/micro+1
            margins = {}
            for bp in range(31):
                rate = point*bp
                invested = ticket/(1+rate) if side=="added" else ticket-ticket*rate
                gross = invested*D("1.007")
                sale = (gross-gross*rate).quantize(micro,rounding=ROUND_DOWN)
                margins[bp] = int((sale-threshold)/micro)
            passing = [bp for bp,margin in margins.items() if margin>0]
            assert passing == list(range(len(passing)))
            assert row["last_passing_bps_in_grid"] == max(passing,default=None)
            assert row["net_by_bps"] == {str(bp):margins[bp] for bp in (0,14,15,25,30)}
            if fee == 21000:
                boundaries[side] = {str(bp):margins[bp] for bp in (14,15,25)}
    return dict(inputs={f:digest(BASE/f) for f in ("Scope.md","Checks.json")},
                verifier=digest(Path(__file__)), method="Decimal dollars, floor sale once",
                computed_grid_cells=186, published_margins_matched=30, matched_last_passing_rates=6,
                net_microdollars_at_21000_lamports_per_leg_by_bps=boundaries,
                paper_fee_values_matched=4, single_negative_maker_credit_matched=True)


if __name__ == "__main__":
    payload=(json.dumps(verify(),sort_keys=True,indent=2)+"\n").encode()
    receipt=HERE/"Decimal.json"
    if sys.argv[1:] == ["--save"]:
        with receipt.open("xb") as f:
            f.write(payload)
    assert receipt.read_bytes()==payload
    print("Independent check matched",digest(receipt))
