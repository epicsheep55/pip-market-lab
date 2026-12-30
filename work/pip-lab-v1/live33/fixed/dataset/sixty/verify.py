"""Isolated offline replay of the frozen chronology audit and the named fiction only."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
STUDY = HERE.parents[1] / "operator" / "sixty"
OLD = "9c01029f53b8a83323a8c6a0a9e15dcb91a8f2edb5ccfc836b48907351063bad"
SECOND = "baa64d108cb3e6fa7fdfafcc2600b6472b0a5220e604c81442e609b1e30f73f6"
SOURCES = "b218a5faa3f500e153a1b2bdd7c26773b98c68b287fb27d51c4305f23a3d6917"
LOCAL = ("Owners.json", "Review.md", "audit.py", "release.py", "verify.py",
         "coverage/chain.py", "coverage/check.py", "critic/First.txt", "critic/check.py",
         "lead/check.py", "lead/fixture.py")
CASES = ("access", "excess", "impact", "missing", "off_band", "positive", "rank",
         "reverse", "safety", "sale_bps", "sale_impact", "sale_missing", "scope",
         "small", "stale", "wrong")
NAMES = ("Research.json", "Round1.json", "Round2.json", "Round3.json",
         "Observations.json", "Detail.json")
COUNT_KEYS = ("assignments", "price", "entry", "sale", "pair_records", "failures")


def need(value):
    if not value:
        raise AssertionError("offline replay mismatch")


def digest(blob):
    return sha256(blob).hexdigest()


def load(name):
    return runpy.run_path(str(HERE / name))


def local():
    return {name:digest((HERE / name).read_bytes()) for name in LOCAL}


def original(folder, case, release, check, build):
    # No directory enumeration outside the explicitly named fictional packets.
    cut_count = {"rank":0, "access":1}.get(case, 12)
    names = (*NAMES, *(f"Cut{j:02}.json" for j in range(1,cut_count+1)))
    root = STUDY / folder / case
    need({f.name for f in root.glob("*.json")} == set(names))
    files = {name:(root/name).read_bytes() for name in names}
    manifest = {name:digest(raw) for name,raw in files.items()}
    # A local checksum replay demonstrates consistency, not independent custody.
    anchor = digest(json.dumps(manifest, sort_keys=True, separators=(",",":")).encode())
    receipt = check(files, release)
    need(receipt["ok"] and not receipt["seals_verified"] and receipt["sha256"] == manifest)
    need(check(files, release, seals=manifest) == dict(receipt, seals_verified=True))
    need(receipt["complete"] is (cut_count == 12))
    c = receipt["counts"]
    need(c["cuts"] == cut_count)
    v = tuple(c[name] for name in COUNT_KEYS)
    if case == "positive":
        need(v == (1,1,1,1,1,0) and c["first_appearances"] == 1 and c["repeats"] == 1
             and c["known_positions"] == 12 and c["rows"] == 2 and c["price_recipients"] == 1)
        r,o,d = [json.loads(files[n]) for n in ("Research.json","Observations.json","Detail.json")]
        need(build(r,o,d) == files)
        for key,bad in (("ranked",2),("slots","2"),("state","empty"),("position",2),
                        ("invalid",1),("selected",0),("ranked",True)):
            d = json.loads(files["Detail.json"])
            d["screens"][0]["health"][key] = bad
            need(not check(build(r,o,d),release)["ok"])
    elif case in ("rank","safety"):
        need(v == (0,0,0,0,0,0))
    elif case in ("reverse","sale_missing","small"):
        need(v == (0,1,0,0,0,0))
    elif case in ("sale_bps","sale_impact"):
        need(v == (1,1,1,1,0,1))
    else:
        need(v == (1,1,1,0,0,1))
    unmarked = release.copy()
    need(unmarked.pop("synthetic") is True)
    err = check(files, unmarked)
    need(not err["ok"] and err["errors"] == ["chain_registration"])
    return dict(manifest_sha256=anchor, files=len(files), complete=receipt["complete"],
                counts={key:c[key] for key in COUNT_KEYS})


def proof():
    need(sys.version_info[:2] == (3,12) and sys.flags.isolated and sys.flags.no_site and __debug__)
    pins = local()
    need(pins["critic/First.txt"] == OLD)
    need((HERE/"coverage/chain.py").read_text().strip() in (HERE/"audit.py").read_text())
    owners = json.loads((HERE/"Owners.json").read_bytes())
    need([x["id"] for x in owners] == ["dataset","coverage","critic"])
    need(all(x.keys() == {"id","task","file"} and x["file"] in pins for x in owners))
    release = load("release.py")
    expected = release["expected"]
    sources = {"v3.py":release["CODE"], "v2.py":SECOND, "Plan.md":release["PLAN"],
               "Sources.json":SOURCES, "../trial03.json":release["TRIAL"]}
    need(all(digest((STUDY / k).read_bytes()) == v for k,v in sources.items()))
    need(expected()["pins"] == json.loads((STUDY/"Sources.json").read_bytes()))
    need(expected(synthetic=True) == dict(expected(),synthetic=True))
    audit = load("audit.py")["check"]
    examples = load("lead/fixture.py")
    fixture = examples["fixture"]
    build = examples["seal"]
    v3 = {key:original("synthetic3",key,expected(synthetic=True),audit,build) for key in CASES}
    old_positive = original("synthetic","positive",dict(expected(synthetic=True),code=SECOND),
                            audit,build)
    critic = load("critic/check.py")
    before = critic["replay_first"](load("critic/First.txt")["check"],fixture)
    coverage = load("coverage/check.py")["check"](audit,fixture)
    challenge = critic["check"](audit,fixture)
    lead = load("lead/check.py")["check"](audit,fixture,build,examples["encode"])
    need(before == {"contradictions_accepted":10})
    need(coverage == dict(controls=12,integrated=75,rejected=91))
    need(challenge["accepted"] == 13 and challenge["rejected"] == 142)
    need(lead["cut_contradiction"] == 13 and lead["early_price"] == 12)
    return dict(replay="synthetic only", independent_external_seals=False,
                local_sha256=pins, source_sha256=sources,
                old_critic=before, coverage=coverage, critic=challenge, lead=lead,
                positive_health_rejections_per_version=7, unmarked_rejections=1+len(v3),
                v2_positive=old_positive, synthetic3=v3)


def encode():
    return (json.dumps(proof(),sort_keys=True,indent=2)+"\n").encode("ascii")


def verify():
    saved = (HERE/"Result.json").read_bytes()
    need(local() == json.loads(saved)["local_sha256"])
    need(saved == encode())
    return "PASS  v3 16 scenarios, v2 positive, 91 chain and 142 critic rejections, lead suite"


if __name__ == "__main__":
    print(verify())
