"""Conditional fixed 50-cent question. No native planner or opening rule."""
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[3]


def require(value):
    if not value:
        raise ValueError("fixed study inconsistency")


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def make():
    require(sys.version_info[:2] == (3,12))
    prior = HERE.parent / "v2/Results.json"
    source = LAB / "live33/fixed/robustness/eight/Result.json"
    require(digest(prior) == "7a8d7366c06749118c49d90fb2e0dca48992682514a221681028f4cdc47e1144")
    require(digest(source) == "8cd055644dc11742d027f0430ece39c13866fc261f82a7831ad440eea0fe0697")
    stress = json.loads(prior.read_bytes())["cases"]["500000"]["gross_minimum_targets"]
    row, = [x for x in json.loads(source.read_bytes())["static"]
            if x["principal"] == 500000 and x["allowance_each"] == 20000]
    upper = row["static_max_minimum_if_74"]
    require(upper == 496300 and row["static_max_before_costs"] == 500000)
    # Internally count one billion units to a dollar. One lamport at $60/SOL
    # is exactly sixty such units, including the half-microdollar deposit tail.
    values = []
    for mark, rate in (("0.995",995), ("1",1000), ("1.005",1005)):
        debit = 500000*max(rate,1000)
        credit = min(rate,1000)
        room = upper*credit - 475000000
        max_each = room//2000
        require(2000*max_each <= room < 2000*(max_each+1))
        for fees,g in (("reference",20000),("ceiling",3000)):
            need = (475000000+2000*g+credit-1)//credit
            require((need-1)*credit-2000*g < 475000000 <= need*credit-2000*g)
            rel = stress[mark]["same_mark_both_legs"][fees]["recover95_no_setup"]
            require((rel-1)*credit-2000*g < debit*95//100 <= rel*credit-2000*g)
            require(rel-need == (2375 if rate > 1000 else 0))
            net = upper*credit-2000*g
            require(net < debit and (net >= 475000000) == (g == 3000))
            caps = []
            for count in (0,1,2):
                entry = debit+1000*g+count*754475*60
                caps.append({"reserved_deposits":count, "entry_nano_usd":entry,
                             "under_62_cent_cap":entry <= 620000000})
                require(entry <= 620000000)
            values.append({"mark":mark,"cost_case":fees, "fee_each_micro_usd":g,
                           "gross_for_literal_floor":need,"gross_for_relative_stress":rel,
                           "static_upper_net_nano_usd":net,"literal_room_nano_usd":net-475000000,
                           "max_equal_whole_micro_usd_fee_each":max_each,
                           "restores_without_setup":False, "cap_tests":caps})
    return {"date_utc":"2026-12-30", "synthetic_only":True, "authority":False, "observed_sales":0,
            "literal_floor_micro_usd":475000, "static_upper_micro_usdc":upper,
            "source_sha256":digest(source),"stress_sha256":digest(prior),
            "script_sha256":digest(Path(__file__)),"plan_sha256":digest(HERE/"Plan.md"),"rows":values}


if __name__ == "__main__":
    output = (json.dumps(make(), indent=2, sort_keys=True)+"\n").encode("utf-8")
    target = HERE / "Results.json"
    if sys.argv[1:] == ["record"]:
        with target.open("xb") as f:
            f.write(output)
    else:
        require(len(sys.argv)==1)
    require(target.read_bytes()==output)
    print("Verified literal 47.5-cent floor, six fee/mark cases, 18 cap comparisons",digest(target))
