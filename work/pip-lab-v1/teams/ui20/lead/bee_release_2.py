"""Cross-check BeeBots release receipts and explicitly retain any peak pointer errors."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys

TEAM = Path(__file__).resolve().parents[1]
HASHES = {}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(name):
    path = TEAM / name
    HASHES[name] = sha(path)
    return json.loads(path.read_bytes())


def main():
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    token, version = sys.argv[1:]
    assert re.fullmatch(r"[a-f0-9]{12}",token) and re.fullmatch(r"\d{2}",version)
    report = TEAM.parents[1] / f"results_room/View-{token}.html"
    digest = sha(report)
    assert digest.startswith(token)
    basic = read(f"lead/Reviewed-{token}.json")
    tested = read(f"lead/Bees-{token}.json")
    table = read(f"copy_critic/BeeCheck-{token}.json")
    high = read(f"chart_gaps/View-{token}-Peaks.json")
    direct = read(f"accessibility/Direct{version}.json")
    layout = read(f"accessibility/ExitWidths{version}.json")
    assert basic["preview"] == digest == tested["preview"] == table["preview_sha256"]
    assert layout["sha256"] == direct["sha256"] == digest == high["sha256"]
    assert table["source_sha256"] == tested["sources"] == high["inputs"]
    assert all(sha(TEAM.parent/path) == h for path,h in tested["sources"].items())
    assert len(tested["screens"]) == 2
    a, b = tested["screens"]
    assert a["states"] == b["states"] and len(a["states"])==16
    assert all(s["direct"]=="#bees" and len(set(s["changes"]))==12 and not s["errors"] for s in (a,b))
    outcomes = Counter(v[2] for v in tested["continuousChoices"])
    assert outcomes=={"next_mark":12,"history_gap":4}
    assert table["known"]==12 and {tuple(k) for k in table["gap_cases"]}=={(row[0],row[1]) for row in tested["continuousChoices"] if row[2]=="history_gap"}
    assert table["combined_above_1000"]==13 and table["combined_above_999"]==16
    assert table["all_three_above_at_once"]==0
    assert not direct["failures"] and not layout["failures"] and not high["errors"]
    assert sum(len(p["states"]) for p in direct["profiles"])==64 and layout["cases"]==608
    hits = [p["ok"] for row in high["results"] for p in row["hits"]]
    assert len(hits)==32 and hits.count(False)==len(high["markerMisses"])
    result = {
        "report":digest, "general_checks":basic["numeric_checks"],
        "common_source_hashes":tested["sources"],"exit_results":dict(outcomes),
        "keyboard_and_touch_rule_activations":sum(s["controlActivations"] for s in (a,b)),
        "direct_profiles":len(direct["profiles"]), "exit_layout_cases":layout["cases"],
        "inside_peak_marker_contacts":len(hits), "wrong_timestamp":hits.count(False),
        "marker_retest_required":not all(hits), "verified_receipts":HASHES, "reader":sha(Path(__file__))
    }
    data=(json.dumps(result,indent=2)+"\n").encode("utf8")
    dest=TEAM / f"lead/Bee-receipt-{token}.json"
    if dest.exists():
        assert dest.read_bytes()==data, "Preserve the earlier release"
    else:
        with dest.open("xb") as f:
            f.write(data)
    print("Matched",token,dict(outcomes),hits.count(False),"of",len(hits),"peak contacts with an incorrect time.")


if __name__=="__main__":
    main()
