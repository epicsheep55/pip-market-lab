"""Read-only, synthetic assignment metadata and arithmetic checks."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
API = HERE.parent / "lead/audit.py"
PIN = "21a08f4e9807f2d37d317b8d6691fbad7eeaf2d7f53704bffb4b1f9bb739c860"


def require(ok, label):
    if not ok:
        raise AssertionError(label)


def challenge(audit, fixture):
    original = fixture()
    registered = {"scheduled":["Order"]*12}
    nominal = 8_000_000 * 75 // 1000
    reference = 10_000_000 * 75 // 1000
    expected = audit(*deepcopy(original), deepcopy(registered))
    a, b = expected["items"]
    require(expected["sizing_reconciled"] is True and expected["schedule_checked"] is True
            and expected["assigned"] == 1 and expected["unresolved_slots"] == 0, "refusal denominator")
    require((a["position"],a["slot"],a["assigned"],a["amount_raw"],a["reference_raw"],
             a["gas_micro"],a["missing"],a["status"]) ==
            (1,1,True,nominal,reference,20000,["whale_wallets"],"assigned_attempt_recorded"), "native")
    require(b["assigned"] is False and b["nominal"] == "macro_unavailable" and b["status"] == "held"
            and b["gas_micro"] == 30000 and b["amount_raw"] == 400000, "held macro")
    unregistered = audit(*deepcopy(original))
    require(unregistered["schedule_checked"] is False and unregistered["sizing_reconciled"] is False
            and unregistered["assigned"] == 1, "unverified registration")
    rejected = []
    probes = {}

    def probe(label, change, test=None):
        obs, detail = deepcopy(original)
        research = deepcopy(registered)
        cycles, diag = obs["cycles"], detail["diagnostics"]
        rows = cycles[0]["rows"]
        env = dict(cycles=cycles, rows=rows, diags=diag, row=rows[0], held=rows[1],
                   diag=diag[0], second=diag[1], feat=diag[0]["features"],
                   attempt=rows[0]["attempt"], schedule=research["scheduled"])
        change(env)
        try:
            out = audit(obs, detail, research)
        except ValueError:
            require(test is None, label)
            rejected.append(label)
            return
        require(test is not None and test(out), label)
        probes[label] = [out["assigned"], out["unresolved_slots"], out["sizing_reconciled"]]

    for label, group, key, wrong in (
        ("native_from_10","diag","target_8",reference), ("wrong_reference","diag","target_10",nominal),
        ("drift_1","row","amount",nominal+1), ("drift_attempt","attempt","amount",nominal-1),
        ("float_nominal","diag","target_8",float(nominal)), ("charge","diag","gas_micro",30000),
        ("missing_macro","feat","btc_change_pct",None), ("uncalm","feat","volatility_pct",12.01),
        ("missing_depth","feat","liquidity_usd",None), ("low_depth","feat","liquidity_usd",49999.99),
        ("invented_whales","feat","whale_wallets",0), ("book_override","feat","equity",10),
        ("moved_slot","diag","slot",3), ("moved_position","diag","position",2),
        ("label_coin","diag","coin",2), ("label_pool","diag","pool",2),
        ("duplicate_coin","held","coin",1), ("bool_slot","row","slot",True),
        ("float_preflight","row","preflight",1.), ("unselected","row","selected",False),
        ("moved_preflight","held","preflight",True), ("intent_method","diag","method","quote"),
        ("intent_bps","diag","bps",75), ("intent_float","diag","bps",74.),
        ("attempt_method","attempt","method","quote"), ("attempt_bps","attempt","bps",75),
        ("held_method","second","method","order"), ("held_bps","second","bps",74),
        ("false_repeat","diag","reason","repeat"),
    ):
        probe(label, lambda e: e[group].update({key:wrong}))
    for group, key in (("feat","whale_wallets"),("feat","liquidity_usd"),("diag","method"),
                       ("diag","bps"),("second","method"),("second","bps"),("attempt","bps")):
        probe("omit_"+group+"_"+key,lambda e:e[group].pop(key))
    probe("changed_backend", lambda e:e["schedule"].__setitem__(11,"Quote"))
    probe("short_schedule", lambda e:e["schedule"].pop())
    probe("row_permutation", lambda e:e["rows"].reverse())
    probe("duplicate_diagnostic", lambda e:e["diags"].append(deepcopy(e["diag"])))
    probe("cycle_reordering", lambda e:e["cycles"].reverse())
    probe("swapped_positions", lambda e:(e["diag"].update(slot=2),e["second"].update(slot=1)))
    probe("diagnostic_order_only", lambda e:e["diags"].reverse(), lambda out:out == expected)
    probe("timeout", lambda e:e["attempt"].update(event="timeout"), lambda out: out == expected)
    probe("no_attempt", lambda e:e["row"].update(attempt=None),
          lambda out:out["assigned"]==1 and out["items"][0]["status"]=="assigned_no_attempt")
    probe("missing_diagnostic", lambda e:e["diags"].pop(0),
          lambda out:out["assigned"]==1 and out["unresolved_slots"]==1 and not out["sizing_reconciled"])
    probe("missing_identity", lambda e:e["row"].update(coin=None),
          lambda out:out["assigned"]==1 and out["unresolved_slots"]==2 and not out["sizing_reconciled"])
    probe("missing_final_slot", lambda e:e["cycles"].pop(),
          lambda out:out["unknown_positions"]==[12] and not out["sizing_reconciled"])

    def repeat(e, reason):
        row = e["rows"].pop()
        row.update(slot=1,coin=1)
        e["cycles"][1]["rows"]=[row]
        e["second"].update(slot=1,position=2,reason=reason)

    probe("repeat_mislabeled", lambda e:repeat(e,"macro_missing"))
    probe("repeat_different_pool", lambda e:repeat(e,"repeat"),
          lambda out:out["assigned"]==1 and out["items"][1]["status"]=="repeat")
    # A different unique ordinal is indistinguishable without a diagnostic identity.
    probe("unbound_coin_ordinal", lambda e:e["row"].update(coin=3), lambda out:out==expected)
    return dict(synthetic=True, scope="assignment_only", native_raw=nominal,
                reference_raw=reference, assumption_per_side_micro=20000,
                registration_required=not unregistered["sizing_reconciled"],
                refusal_assigned=expected["assigned"], rejected_count=len(rejected),
                rejected=rejected, probe_columns=["assigned","unresolved_slots","sizing_reconciled"],
                probes=probes, limitations=["no independent clock","no identity proof without binding labels",
                                           "no price, outcome, authority or funding inference"])


def check():
    require(sha256(API.read_bytes()).hexdigest()==PIN,"changed assignment verifier")
    mod=run_path(str(API))
    return dict(audit=PIN, results=challenge(mod["audit"],mod["fixture"]))


if __name__=="__main__":
    print(json.dumps(check(),indent=2,sort_keys=True))
