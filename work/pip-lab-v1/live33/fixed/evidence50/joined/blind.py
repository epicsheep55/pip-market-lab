"""Verify the prior routing fixtures and the frozen pre-comparison expectations."""
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
import json
import runpy

HERE = Path(__file__).resolve().parent
PINS = {
    "Prediction.json":"45102e70c11e7ee66d06f2a1ec6388ef279dd98be5487a73c086b2f6fdee6dcc",
    "expected.py":"4c6fe27fda9438015f66a38ecba9c94bcde4f847cad6f1e89571c73dd271c6e7",
    "Owners.json":"2c513503bd80aae7f6e2b5b6b837d75053e2f4c8263257c85f32be92cfb87c7e",
    "controls/check.py":"2c17ee07242449b9dc9f6c7fe61e7cdeb5842f8dba1e92af480a78c6babf81d0",
    "critic/check.py":"d0dcf09b8d9dcf432ebde49d9ce804bbe2e0aea0d1510f8ecb0b441c4703aef8",
    "../../routing/actual/first/Observed.json":"2fc4a16706369e6e944c10c4a600220297a2b62ea1df1e13c54eada73fcca558",
    "../../routing/actual/Result.json":"074459366c4a5d58456d160cac422c401cf9b869980c441225b5ba89ac5cbc35",
}


def blind():
    def eq(a,b):
        if a != b or type(a) is not type(b):
            raise ValueError((a,b))
    def read(f):
        return json.loads((HERE / f).read_bytes())
    for key, pin in PINS.items():
        eq(sha256((HERE/key).read_bytes()).hexdigest(),pin)
    predicted = runpy.run_path(str(HERE/"expected.py"))
    model = predicted["predict"]()
    eq(predicted["canonical"](model), (HERE/"Prediction.json").read_bytes())
    controls = runpy.run_path(str(HERE/"controls/check.py"))["proof"]()
    critic = runpy.run_path(str(HERE/"critic/check.py"))["proof"]()
    eq((controls["checks"],critic["checks"]),(27,11))
    eq(critic["live_authority"],False)
    eq(critic["verified_trades"],0)
    eq(model["book"]["cash"],controls["cash"])
    eq(model["calm_mid"]["native"],controls["native"])
    eq(model["calm_mid"]["reference"],controls["reference_control"])
    eq(model["entry_sizing"]["full_capacity"],controls["initial_capacity"])
    eq(model["entry_sizing"]["max_reserve"],controls["max_reserve_for_nominal_lamports"])
    prior = read("../../routing/actual/Result.json")
    first = read("../../routing/actual/first/Observed.json")
    eq(first["status"],"exit reference pacing incomplete")
    eq(len(first["cases"]),4)
    eq(first["return_started"], False)
    eq(prior["external_calls"],0)
    eq(prior["cases"]["600000_study_order_reported_75"]["reason"],"reported_bps")
    for name, m in model["methods"].items():
        key = name.lower()
        independent = controls["methods"][key]
        chosen = prior["cases"]["600000_study_"+key+"_none"]
        eq(chosen["status"],"receipt_only")
        eq(chosen["authority"],False)
        eq(chosen["synthetic"],True)
        eq(chosen["inputs"], [m["amount"],m["buy_min"]])
        eq([z["nominal"] for z in chosen["templates"]], [m["buy_nominal"],m["sell_nominal"]])
        eq([z["minimum"] for z in chosen["templates"]], [m["buy_min"],m["sell_min"]])
        eq([z["bps"] for z in chosen["templates"]], m["reported_bps"])
        eq(chosen["net_before_rent"],m["reference"]["net_before_deposit"])
        eq(prior["dispatcher_floor"][name], "entry invalid screening amount")
        eq(prior["cases"]["800000_study_"+key+"_none"]["reason"], "cost_cap")
        if name=="Order":
            eq(first["other_controls"]["600000_study_order_none"],[m["amount"],m["buy_min"],m["sell_min"]])
        else:
            eq("600000_study_build_none" in first["cases"],True)
        for left,right in [("entry_input","amount"),("entry_minimum","buy_min"),("reverse_input","sell_in"),
                           ("reverse_nominal","sell_nominal"),("reverse_minimum","sell_min")]:
            eq(independent[left],m[right])
        for label in ("reference","network"):
            eq(independent[label+"_net_before_setup"],m[label]["net_before_deposit"])
        for label,stem in (("none","without_setup"),("one","with_setup")):
            cost = m["deposits"][label]
            eq(cost["cash_break_even"],controls["restore_"+stem])
            eq(F(cost["entry"]), F(controls["entry_"+stem]))
            gap = independent["gap_without_setup" if label=="none" else "gap_with_locked_setup"]
            eq(F(cost["delta_locked"]), -F(gap))
            eq(cost["cash_restored"],False)
            eq(cost["opening_ok"],True)
        eq(m["deposits"]["unproved"]["cash_restored"],None)
        eq(m["deposits"]["two_as_negative"]["opening_ok"],False)
        # Strict > 85%, never >=. Compare both sides as exact integer products.
        n = m["max_deposit_for_opening"]
        for delta,ok in [(0,True),(1,False)]:
            eq(579000*20*1000 > 17*(603000*1000+60*(n+delta)),ok)
    return model


if __name__ == "__main__":
    blind()
    print("PASS frozen predictions, prior synthetic holds, lots and cost ladder",PINS["Prediction.json"])
