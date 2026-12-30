"""Consolidate the PIP-182 evidence without changing any original record."""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent
SEALED = "ea7e7dc869f3cc1d7d852cf6c985ac242240f4a4938c216560b19fa56758fafb"


def check(test, message="Receipt mismatch"):
    if not test:
        raise ValueError(message)


def checksum(blob):
    return sha256(blob).hexdigest()


def run():
    target = ROOT/"Receipt.json"
    check(target.resolve() == target)
    raw = {p.relative_to(ROOT).as_posix():p.read_bytes()
           for p in sorted(ROOT.rglob("*")) if p.is_file() and p != target}
    fingerprint = {k:checksum(v) for k,v in raw.items()}
    data = lambda name: json.loads(raw[name+".json"])
    controls = ROOT.parent.parent/"three_places"
    lead = data("Computed")
    proof = data("Freeze")
    numbers = data("Comparisons")
    accounts = {(x["window"],x["cost"],x["mode"]):x for x in data("Accounts")}
    match = data("second_reader/Match")
    second = data("second_reader/Reconstruction")
    agreement = data("counterexample/Agreement")
    challenge = data("counterexample/Challenge")
    critic = data("counterexample/Source")
    constrained = data("counterexample/Funded")
    margins = data("Readback")
    capacity = data("Capacity")
    check(fingerprint["Computed.json"] == SEALED == match["primary"] == agreement["lead"]
          == challenge["seal"] == capacity["primary"] == margins["primary"])
    check(fingerprint["Freeze.json"] == lead["freeze"])
    check(fingerprint["Plan.md"] == second["plan"] == proof["plan"] == critic["lead"])
    check(fingerprint["replay.py"] == challenge["lead"] == proof["method"])
    check(checksum((controls/"Source.json").read_bytes()) == proof["source"]
          == second["source"] == critic["manifest"] == margins["source"])
    check(checksum((controls/"Computed.json").read_bytes()) == proof["controls"] == second["old"])
    check(critic["price_rows"] == 31044 and critic["calendar_days"] == 2587)
    check(all(fingerprint[k] == v for k,v in lead["files"].items()))
    check(fingerprint["second_reader/Reconstruction.json"] == match["independent"])
    check(fingerprint["second_reader/verify.py"] == match["method"])
    check(all(fingerprint["second_reader/"+k] == v for k,v in second["code"].items()))
    check(match["comparisons"] == numbers and numbers["passes"] == {"Absolute":False,"Relative":False})
    check(match["matched_primary"] == {"Accounts":20,"Daily":25260,"Sales":975,"Declined":433,"Decisions":2160})
    check(match["matched_pairs"] == len(raw["Paired.csv"].splitlines())-1 == 821)
    check(agreement["active_ledger_rows"] == {"refused":433,"reviews":2160,"sales":963})
    check(agreement["synthetic"] == fingerprint["counterexample/Challenge.json"])
    check(agreement["total_tests"] == challenge["total"] == sum(challenge["checks"].values()) == 135)
    check(agreement["method"] == fingerprint["counterexample/reconcile.py"])
    check(agreement["bounds"] == fingerprint["counterexample/Bounds.json"])
    check(agreement["funded"] == fingerprint["counterexample/Funded.json"])
    check(fingerprint["counterexample/Witness.json"] == constrained["witness"])
    check(fingerprint["profile.py"] == margins["method"] and fingerprint["Readback.md"] == margins["scope"])
    check(fingerprint["Longer.csv"] == margins["delays"] and fingerprint["Contributions.csv"] == margins["names"])
    check(fingerprint["ceiling_check.py"] == capacity["method"] and fingerprint["Capacity.md"] == capacity["scope"])
    check(all(fingerprint["counterexample/"+k] == v for k,v in capacity["earlier_checks"].items()))
    check(len(capacity["results"]) == 18)
    for key, d in agreement["accounts"].items():
        w, m, c = key.split("/")
        win = "early" if w == "earlier" else w
        a = accounts[win,c,m]
        check(all(d[k] == a[k] for k in ("sales","rejected","net")))
        check(d["reviews"] == a["weeks"] and a["missing"] == 0)
        cash_test = capacity["results"][win+"/"+c+"/"+m]
        unbounded = capacity["results"][win+"/relaxed/"+m]
        check(cash_test["certificate_verified"])
        check(cash_test["ceiling"] == d["with_funding_max"] >= a["sales"])
        check(a["ceiling_names"] == cash_test["proposed"] == unbounded["proposed"])
        check(unbounded["ceiling"] == d["structural_max"] >= cash_test["ceiling"])
        if w == "later" and m != "Keep":
            check(unbounded["ceiling"] < 100)
    links = 0
    for name, body in raw.items():
        if not name.endswith(".md"):
            continue
        for href in re.findall(r"\]\(([^)]+)\)", body.decode()):
            p = ((ROOT/name).parent / href).resolve()
            check(p == target or p.exists(), "Missing link "+name+" / "+href)
            links += 1
    report = raw["README.md"].decode()
    for k, a in accounts.items():
        w,c,mode = k
        if mode == "Cash":
            check(a["final"] == 8_000_000)
            continue
        balance = "$%.6f" % (a["final"]/1_000_000)
        check((balance if mode == "Hold" else f'{balance} ({a["sales"]})') in report)
        if mode in ("Relative","Absolute"):
            changes = [a["without_best"],a["without_asset"],a["without_year"]]
            labels = [("+" if n>=0 else "−")+"$%.6f"%(abs(n)/1_000_000) for n in changes]
            check(f'{a["drawdown_pct"]:.2f}% | '+" | ".join(labels)+" |" in report, str(k))
    result = dict(study="PIP-182", links=links, files=len(fingerprint), verdict="Reject both",
                  primary=SEALED, primary_matches=match["matched_primary"], paired=match["matched_pairs"],
                  capacity_cases=len(capacity["results"]), funded_schedules=len(constrained["limits"]),
                  challenge_fixtures=agreement["total_tests"], sha256=fingerprint)
    out = (json.dumps(result,indent=2,sort_keys=True)+"\n").encode()
    if not target.exists():
        with target.open("xb") as stream:
            stream.write(out)
    check(target.read_bytes() == out)
    print(checksum(out),len(fingerprint),"files",links,"links",result["verdict"])


if __name__ == "__main__":
    check(sys.version_info[:2] == (3,12) and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site)
    run()
