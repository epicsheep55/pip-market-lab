"""Confirm that the independent reviews checked these exact files and results."""
from pathlib import Path
from hashlib import sha256
import json
import re
import sys

ROOT = Path(__file__).resolve().parent
EXACT = "049b5196cb6baadbbca7821e51b80cc112c6f348ca09796e69a4c946e6d07f09"


def need(ok):
    if not ok:
        raise ValueError("Receipt check failed")


def run():
    receipt = ROOT / "Receipt.json"
    need(receipt.resolve() == receipt)
    sources = {p.relative_to(ROOT).as_posix(): p.read_bytes()
               for p in sorted(ROOT.rglob("*")) if p.is_file() and p != receipt}
    hashes = {k: sha256(b).hexdigest() for k, b in sources.items()}
    docs = {k: json.loads(b) for k, b in sources.items() if k.endswith(".json")}
    links = 0
    for name, data in sources.items():
        if not name.endswith(".md"):
            continue
        for href in re.findall(r"\]\(([^)]+)\)", data.decode("utf8")):
            path = ((ROOT / name).parent / href).resolve()
            need(path == receipt or path.exists())
            links += 1
    main = docs["Results.json"]
    audit = docs["Attribution.json"]
    counter = docs["counterexample/Agreement.json"]
    match = docs["second_reader/Match.json"]
    tape = docs["tape_check/Evidence.json"]
    timing = docs["tape_check/Timing.json"]
    need(hashes["Results.json"] == EXACT == audit["result"] == counter["primary"] == match["primary"])
    need(main["plan"] == hashes["Plan.md"] == tape["lead_plan"] == docs["counterexample/Challenge.json"]["lead_plan"])
    need(hashes["switch.py"] == main["method"] and hashes["audit.py"] == audit["audit"])
    need(audit["scope"] == hashes["Attribution.md"] == counter["components_protocol"])
    need(all(hashes[k] == v for k, v in main["files"].items()))
    need(timing["sources"]["Decisions.csv"] == hashes["Decisions.csv"])
    need(timing["sources"]["Evidence.json"] == hashes["tape_check/Evidence.json"])
    need(counter["challenge"] == hashes["counterexample/Challenge.json"])
    need(match["independent"] == hashes["second_reader/Reconstruction.json"])
    need(main["rows"] == audit["verified_rows"] == counter["rows"] == sum(match["daily"].values()) == 11680)
    need(64 == audit["accounts"] == counter["accounts"] == match["reconciliation"]["account_summaries"])
    need(10 == len(audit["incomplete"]) == match["daily"]["unpriced"])
    need(107 == sum(match["weeks"].values()) and 9 == match["weeks"]["active"])
    need(2286 == sum(match["shadow"].values()) and 4193 == counter["cases"])
    need(sum(x["different"] for x in audit["cautious"].values()) == 1)
    need(sum(x["archive_counts"]["monthly_zips"] for x in tape["groups"].values()) == 343)
    need(sum(x["full"]["hours"] for y in tape["groups"].values() for x in y["by_pair"].values()) == 250488)
    need(main["eligible_for_research"] is False and match["verdict"] is False)
    for code, item in counter["cautious"].items():
        window, case = code.rsplit("/", 1)
        account = main["windows"][window][case]["accounts"]["cautious"]
        need(account["net"] == item["net"] < 0)
        need(account["without_best_asset"] == item["ex_best_asset"])
        need(account["without_best_sale"] == item["ex_best_sale"])
        need(audit["cautious"][window]["gross_without_best"] == item["ex_best_gross"])
    obj = dict(study="PIP-169", result="reject", links=links, counts=dict(rows=11680, accounts=64,
               incomplete=10, synthetic_checks=4193, active_week_records=9, changed_style_from_prior=1),
               sha256=hashes)
    body = (json.dumps(obj, sort_keys=True, indent=2)+"\n").encode()
    if not receipt.exists():
        with receipt.open("xb") as f:
            f.write(body)
    need(receipt.read_bytes() == body)
    print(sha256(body).hexdigest(), len(hashes), "files", links, "links", obj["result"])


if __name__ == "__main__":
    need(sys.version_info[:2] == (3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    run()
