"""Read-only cross-check of source, anonymous arithmetic and adversarial tests."""
from hashlib import sha256
from pathlib import Path
import json
import re
from runpy import run_path
import sys

HERE=Path(__file__).resolve().parent


def read(name):
    return json.loads((HERE/name).read_bytes())


def verify():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated
            and sys.flags.dont_write_bytecode and sys.flags.no_site):
        raise RuntimeError("Use Python 3.12 -B -I -S")
    before=set(sys.modules)
    pins=read("Agreement.json")["files"]
    for name,expected in pins.items():
        assert sha256((HERE/name).read_bytes()).hexdigest()==expected,name
    for path in HERE.rglob("*.md"):
        prose=re.sub(r"```.*?```","",path.read_text(encoding="utf8"),flags=re.DOTALL)
        for link in re.findall(r"\]\(([^)]+)\)",prose):
            assert (path.parent/link.split("#")[0]).exists(),(path,link)
    owners=read("Owners.json")
    assert [o["id"] for o in owners]==["ideas","residual","critic"]
    assert all(o["task"] and o["file"] in pins for o in owners)
    def check(src,receipt):
        result=run_path(str(HERE/src))["check"]()
        assert result==read(receipt),src
        return result
    static=check("residual/check.py","residual/Map.json")
    tests=check("lead/stress.py","lead/Stress.json")
    arithmetic=check("critic/check.py","critic/Trial02.json")
    attacks=check("critic/gate.py","critic/Gate.json")["results"]
    probe=run_path(str(HERE/"lead/sizing.py"))
    assert all(static[k]==h for k,h in probe["VERSIONS"].items())
    assert static["sizing_features"]==sorted(probe["FIELDS"])
    assert static["old_scope_cents"]==[40,60] and static["cash_39_cents"]==[39]*3
    assert len(tests["missing_stress"])==arithmetic["missing_field_combinations"]==32
    assert tests["processed_prices"]==tests["processed_ballots"]==tests["trade_credit"]==0
    assert tests["default_plan_gas_micro"]==20000
    assert tests["cases"]["no_evidence"]["native_check"]["gas_micro"]==30000
    assert tests["cases"]["no_whales"]["native_check"]["amount_raw"]==600000
    assert tests["cases"]["upper"]["native_check"]["amount_raw"]==800000
    assert len(tests["rejected"])==9
    names=dict(native_8="eight_direct", fixed_10="ordinary_fixed", control_828="control_828_direct",
               retained_828_equity_10="control_828_watch", retained_8_equity_10="eight_watch")
    for name,record in arithmetic["profiles"].items():
        rows=[tests["cases"][k]["amounts"][name] for k in ("low","middle","upper")]
        assert rows==[record["probes"][k][0] for k in ("base","middle","high")]
        if name in names:
            row=static["amounts_cents"][names[name]]
            assert rows==[a*10000 for a in row["tiers"]]
            assert [record["minimum_raw"],record["maximum_raw"]]==[a*10000 for a in row["bounds"]]
        if name=="retained_828_equity_8":
            assert rows==[a*10000 for a in static["control_828_at_current_800_cents"]]
    assert arithmetic["checks"]==329 and attacks["frame_checks"]==343
    assert sum( v for k,v in attacks.items() if k.endswith("_rejections"))==1013
    assert not any(n.split(".")[0] in {"data","live","httpx","requests","solders"}
                   or n in {"core.pipeline","core.voting_engine","core.portfolio","agents.registry"}
                   for n in set(sys.modules)-before)
    return "7 profiles, 32 missing-input combinations, 329 staged and 343 projected checks, zero pricing or authority"


if __name__=="__main__":
    print("PASS",verify())
