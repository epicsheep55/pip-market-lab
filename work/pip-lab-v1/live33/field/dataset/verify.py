"""Compare frozen receipt bytes to a fresh calculation over anonymous inputs only."""
from copy import deepcopy
from collections import Counter
from pathlib import Path
import json, runpy, sys

HERE = Path(__file__).resolve().parent
P = runpy.run_path(str(HERE/"packet.py"))
need = P["require"]
INITIAL = "84df5cca6a6fcfd1fc5c49670f7cafa82f9fdc0be047c4cb1703db996c77b440"
FINAL = "3c6a3510d3ab42cde4643d9d226ddd4965dc8eac1fee4377a2b398e6d7b4e55f"


def negative():
    rejected = 0
    def reject(fn, *args):
        nonlocal rejected
        try:
            fn(*args)
        except ValueError:
            rejected += 1
            return
        raise AssertionError("invalid input accepted")
    for malformed in (b'{"cycle":1,"cycle":2}', b'{"a":{"a":3,"a":5}}', b'{"a":NaN}', b'[]'):
        reject(P["parse"], malformed)
    allowed = P["vocab"]()
    screen = P["read_packet"]()[2][0]
    for key, value in (("projected",1),("technical_pass",0),("state","new"),
                       ("skipped", 1), ("at",float("inf")), ("extra",0),
                       ("label_totals",{"safety":2,"unapproved_text":1})):
        reject(P["screen_check"],dict(screen,**{key:value}), allowed)
    for key, value in (("workers",True), ("reports",2), ("complete",1),
                       ("risk_outage",0), ("now_ms", 0), ("fresh_until_ms", 1)):
        altered = deepcopy(screen)
        altered["counts"][key] = value
        reject(P["screen_check"], altered, allowed)
    # A missing denominator stays unknown even when all other fields reconcile.
    altered = deepcopy(screen)
    altered["counts"].update(reports=None, omissions=None)
    P["screen_check"](altered, allowed)
    return rejected


def check():
    need(sys.version_info[:2] == (3,12), "Python 3.12")
    first = (HERE/"FirstReceipt.json").read_bytes()
    need(P["digest"](first)==INITIAL and P["encode"](P["build"]())==first, "first changed")
    P["COVERAGE"]["negative_control"]()
    subsets=runpy.run_path(str(HERE/"coverage/followup.py"))["check"]()
    critic=P["CRITIC"]["adverse"]()
    output={"first_verified":True,"subset_controls":subsets["subsets"],
            "ballot_controls":len(critic["rejected"]), "schema_rejections":negative()}
    final = HERE/"Receipt.json"
    r=P["build"](True)
    raw=final.read_bytes()
    need(P["digest"](raw)==FINAL and P["encode"](r)==raw,"final changed")
    rows=P["read_packet"](True)[2]
    labels=Counter()
    for s in rows:
        labels.update(s["label_totals"])
    need(labels==dict(safety=21,recency=1,entry_split_refused=9),"labels changed")
    need(Counter(s["gate"] for s in rows)==dict(no_checks=4,partial_reports=1,no_pair=7),"gate totals")
    need([(s["cycle"],s["counts"]["requested"]) for s in rows if s["counts"]["omissions"]]
         ==[(17743,0)],"report gap")
    need(not any(s["technical_pass"] for s in rows),"unexpected service pass")
    timing=runpy.run_path(str(HERE/"coverage/timing.py"))["check"](rows)
    ballot=runpy.run_path(str(HERE/"critic/final.py"))["check"]()
    need(ballot["screens"]==timing["observed"]==len(rows)==12 and r["aggregate_complete"],"coverage")
    output.update(cycles=len(r["cycles"]),missing=r["sequence"]["missing"], labels=labels,
                  aggregate_complete=r["aggregate_complete"])
    return output


if __name__ == "__main__":
    print(json.dumps(check(),sort_keys=True))
