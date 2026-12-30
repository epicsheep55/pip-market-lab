"""Reproduce the public coverage and synthetic tests. No live imports or writes."""
from pathlib import Path
from hashlib import sha256
import json
import runpy
import sys

HERE = Path(__file__).resolve().parent
PIN = "e1ec78ec6bf85e4c821a245d340b2a16ab6b4f06acafa4ffc6384e4fd32dd75b"


def read(name):
    return json.loads((HERE/name).read_bytes())


def digest(name):
    return sha256((HERE/name).read_bytes()).hexdigest()


def reproduce(src, function, out):
    result = runpy.run_path(str(HERE/src))[function]()
    assert result == read(out), out
    return result


def verify():
    if (not __debug__ or sys.version_info[:2] != (3,12)
        or not (sys.flags.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site)):
        raise RuntimeError("Use Python 3.12 -B -I -S with assertions")
    assert digest("Sources.json") == PIN
    for name, pin in read("Sources.json").items():
        assert digest(name) == pin, name
    owners = read("Owners.json")
    assert [o["id"] for o in owners] == ["ideas","residual","critic"]
    assert all(set(o)=={"id","task","file"} and o["task"] and o["file"] in read("Sources.json") for o in owners)
    assert read("../eight/critic/Checked.json")["cases"] == 208
    before = set(sys.modules)
    original = reproduce("lead/archive.py","measure","lead/Observed.json")
    coverage = reproduce("residual/coverage.py","check","residual/Coverage.json")
    counter = reproduce("residual/identify.py","check","residual/Identity.json")
    independent = reproduce("critic/upper.py","verify","critic/Upper.json")
    assert original["archive_sha256"] == coverage["projection_sha256"] == independent["source_sha256"]
    assert coverage["cycles"] == 60 and coverage["distinct_times"] == 149
    assert coverage["markets_revisited"] == 18 and coverage["subsequent_market_reviews"] == 126
    assert counter["same_market_same_fee_changes"] == 10 and not counter["size_intersection_raw"]
    for key,group in original["observed"].items():
        other = independent["all"] if key=="all" else independent["by_principal_raw"][key]
        n = coverage["observations"] if key=="all" else coverage["principal_raw"][key]
        assert n == group["rows"] == other["reviews"]
        assert group["assets"] == group["markets"] == other["markets"]
        for primary,reference in (("repeats","repeats"),("quoted","quoted"),("fresh","verified_at_review"),
                                  ("rug","rug_yes"),("macro","macro_yes"),("migration","migration_yes"),
                                  ("veto","veto"),("risk_pair","neither_veto"),("chart_unknown","trigger_unknown"),
                                  ("risk_migration","verified_three_yes_no_veto")):
            assert group[primary] == other[reference], (key,primary)
        assert [group["joint_min"],group["joint_max"]] == other["joint_with_trigger_bounds"] == [0,0]
        assert group["veto"] == n == group["chart_unknown"] and group["macro"] == 0
    assert set(original["eight_dollar_requested"]) == {"all","400000","600000","800000"}
    assert all(d==dict(principal_rows=0,quoted_rows=0,evaluable=0,joint=None)
               for d in original["eight_dollar_requested"].values())
    sim = reproduce("lead/project.py","calculate","lead/Synthetic.json")
    adverse = reproduce("critic/adverse.py","verify","critic/Adverse.json")
    assert adverse["count"] == 26 and adverse["synthetic"] and sim["synthetic"]
    assert not any(n.startswith(("live.","data.")) or n in ("core.portfolio","core.voting_engine",
                   "agents.registry","core.pipeline") for n in set(sys.modules)-before)
    assert [r["joint"] for r in sim["rows"]] == [True,True,True,None,None,False,False,None]
    for key,rows,evaluable,joint,markets in (("all",8,5,3,2),("400000",4,2,1,1),
                                            ("600000",2,1,1,1),("800000",2,2,1,1)):
        group = sim["summary"][key]
        assert (group["rows"],group["evaluable"],group["joint"],group["joint_markets"],
                group["planning_cost_ok"]) == (rows,evaluable,joint,markets,0)
    return "151 reviews, 25 markets, 0 matching sizes, 8 synthetic rows, 26 challenges, 0 market credit"


if __name__ == "__main__":
    print("PASS",verify())
