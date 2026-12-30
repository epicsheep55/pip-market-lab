"""Verify report links, table figures and independent receipts."""
import json
import re
from study import HERE, digest, write, json_bytes

def main():
    links = 0
    inventory = {}
    for doc in HERE.rglob("*.md"):
        for link in re.findall(r"\]\(([^)]+)\)", doc.read_text(encoding="utf-8")):
            assert (doc.parent/link).is_file(), (doc.name,link)
            links += 1
    results = json.loads((HERE/"Results.json").read_bytes())
    rows = [line for line in (HERE/"README.md").read_text(encoding="utf-8").splitlines()
            if line.startswith("| ") and "–" in line]
    assert len(rows) == 8
    for i, line in enumerate(rows):
        a,b = results[2*i:2*i+2]
        assert a["failed"] and b["failed"]
        assert (a["cost"],b["cost"]) == ("standard","stress")
        cells = [s.strip() for s in line.split("|")][2:-1]
        amounts = [a["laggard"]["final"], b["laggard"]["final"], a["peer"]["final"], a["first"]["final"], a["sol"]["final"]]
        expected = [str(a["laggard"]["sales"])]+["Unknown" if x is None else f"{x/1e6:.4f}" for x in amounts]
        assert cells == expected,(cells,expected)
    review = json.loads((HERE/"verify/Comparison.json").read_bytes())
    assert not review["errors"] and review["lead_receipt"] == digest(HERE/"Receipt.json")
    assert review["replica"] == digest(HERE/"verify/After.json")
    gap = json.loads((HERE/"critic/Gap.json").read_bytes())
    assert gap["source_report_sha256"] == digest(HERE/"Gap_check.json")
    assert gap["trace_sha256"] == digest(HERE/"Gap_check.csv")
    for group,stats in json.loads((HERE/"Gap_check.json").read_bytes())["standard_histories"].items():
        assert stats == gap["rechecked"][group]["verified"]
    for item in HERE.rglob("*"):
        if item.is_file() and item.name!="Handoff.json":
            inventory[item.relative_to(HERE).as_posix()] = digest(item)
    result = dict(links=links, table_fields=48, errors=0, contributors=["lead","verifier","critic"],
                  fresh_observations=0, hypotheses=1, live_orders=0, qualified=0, files=inventory)
    print(write("Handoff.json",json_bytes(result)))

if __name__ == "__main__":
    main()
