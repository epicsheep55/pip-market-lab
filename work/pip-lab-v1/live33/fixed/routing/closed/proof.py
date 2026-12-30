"""Read sealed observations, then run separate controls. Never execute the collector."""
from collections import Counter
from itertools import product
import json
from pathlib import Path
from runpy import run_path
import sys


HERE = Path(__file__).resolve().parent


def need(ok, why):
    if not ok:
        raise AssertionError(why)


def load(path):
    return run_path(str(HERE / path))


def observed(bounds):
    counts = bounds["check"]()
    plan, cycles, detail = bounds["bundle"]()
    keys = bounds["index"]([r for r in detail["requests"] if r["kind"] == "entry"])
    diag = bounds["index"](detail["diagnostics"])
    rows, assignments, seen = [], [], set()
    for cycle in cycles:
        pos = cycle["position"]
        method = {"A":"order", "B":"build"}[plan[pos-1]]
        for r in cycle["rows"]:
            item = dict(position=pos, slot=r["slot"], coin=r["coin"], pool=r["pool"],
                        round=(pos-1)//4+1, scheduled=method, earlier_start=r["started"],
                        state=diag[(pos,r["slot"])]["reason"])
            need((r["coin"] in seen) == (item["state"] == "repeat"), "reservation")
            seen.add(r["coin"])
            if r["attempt"] is not None:
                need((pos,r["slot"]) in keys and item["state"] == "assigned", "dispatch")
                item.update(amount=r["amount"], refusal=r["attempt"]["reason"])
                assignments.append(item)
            rows.append(item)
    need([r["refusal"] for r in assignments] == [
         "entry_route_refused","entry_wrong_pool","entry_response","entry_impact","entry_impact"],
         "changed refusals")
    need(len(keys) == len(assignments) == counts["assigned"] == 5, "dispatch count")
    group = Counter((r["round"],r["scheduled"],r["amount"]) for r in assignments)
    cells = []
    for key in product((1,2,3),("order","build"),(500000,750000)):
        n = group[key]
        cells.append(dict(round=key[0],method=key[1],amount=key[2],assigned=n,
                          entry_refused=n,exits=0,pairs=0,coverage=0 if n else None))
    need(sum(c["assigned"] for c in cells) == len(assignments) and
         len(rows) == 36 and all(r["earlier_start"] is False for r in rows), "original slots")
    need(sum(r["scheduled"] == "build" for r in assignments) == 1, "Build comparison scope")
    return dict(summary=counts, slots=rows, cells=cells,
                existing_build_assignments_in_scope_if_direct=counts["retained_by_method_size"]["build_500000"],
                reverse_requests=0, price_requests=sum(r["kind"]=="price" for r in detail["requests"]))


def check():
    denied = []
    def audit(event, args):
        if event.startswith(("socket.", "subprocess.")) or event == "os.system":
            denied.append(event)
            raise PermissionError("offline controls only")
    sys.addaudithook(audit)
    data = observed(load("barriers/bounds.py"))
    critic = load("critic/check.py")["check"]()
    need(sum(critic["parser_examples"].values()) == 23 and
         critic["study_orders"] + critic["study_builds"] == data["summary"]["assigned"],
         "independent study totals")
    fixtures = load("compatibility.py")["check"]()
    need(not denied, "external operation attempted")
    return dict(observed=data, counterexamples=critic, synthetic_shapes=fixtures)


if __name__ == "__main__":
    print(json.dumps(check(),sort_keys=True))
