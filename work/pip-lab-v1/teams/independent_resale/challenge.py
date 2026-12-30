"""Challenge the count-only reader with invented visits, then compare frozen receipts."""
from pathlib import Path
import sys
import json
from collections import Counter
from hashlib import sha256
from dataclasses import replace
from fractions import Fraction as F

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import count as c


def checks():
    tests = []
    def check(q):
        c.insist(q, "failed synthetic case")
        tests.append(True)

    key = ("A", "B", "C", "D", "E")
    x = c.Lot(90, 10, 500000, 506201, 1, True, 7)
    a = c.Visit(100, 1, key, x, None, False, True)
    b = c.Visit(1000, 2, key, replace(x,requested=995), None, False, True)
    def dry(visits, supposed):
        outcome = c.follow([a]+visits,[a],900,1800)["results"]
        check(outcome == Counter([supposed]))
    dry([], "absent")
    dry([b], "exact_positive")
    dry([replace(b,clock=1900)], "exact_positive")
    dry([replace(b,clock=F(9999,10)),replace(b,clock=F(19001,10))], "absent")
    dry([b,b], "followup_tie")
    dry([replace(b,cycle=1)], "cycle")
    dry([replace(b,quote=None,issue="test"),replace(b,clock=1010,cycle=3)], "unusable")
    for i in range(5):
        mismatch = list(key)
        mismatch[i] += "X"
        dry([replace(b,key=tuple(mismatch))], "absent")
    def sale(outcome, **changes):
        dry([replace(b,quote=replace(b.quote,**changes))],outcome)
    sale("larger", units=11)
    sale("partial_positive", units=9)
    sale("partial_unproven", units=9, minimum=506200)
    sale("exact_unproven", minimum=506200)
    sale("exact_unproven", rate=F(999,1000))
    sale("precision_mismatch", precision=6)
    sale("request_before_decision", requested=100)
    check(replace(x,cost=793800).affordable)
    check(not replace(x,cost=793801).affordable)
    check(not replace(x,cost=419999).affordable)
    check(not replace(x,cost=793800,rate=F(10001,10000)).affordable)
    return len(tests)


def compare():
    independent = json.loads((HERE/"Independent.json").read_bytes())
    op_path = c.DOCS / "Coverage.json"
    operator = json.loads(op_path.read_bytes())
    rows, source, full = c.load()
    c.insist(operator["prefix_sha"] == source == independent["source_sha256"])
    c.insist(operator["retained_sha"] == full == independent["combined_sha256"])
    c.insist(operator["rows"] == independent["coverage"]["total"])
    c.insist(operator["gaps_over_90s"] == 0 and operator["longest_gap_seconds"] <= 60)
    starts = [v for v in rows if v.clock < c.STOP and v.quote and v.chart and
              100*(v.quote.back-c.TWO_FEES) >= 95*v.quote.cost*max(1,v.quote.rate)]
    c.insist(Counter(str(v.quote.cost) for v in starts) == operator["sizes_usdc_millionths"])
    tops = {"within":0, "outside":0}
    index = {(v.clock,v.key):"within" if v.quote.affordable else "outside" for v in starts}
    for file in c.PUBLIC.glob("decisions*.jsonl"):
        with file.open("rb") as f:
            for line in f:
                r = json.loads(line,parse_float=c.Decimal)
                if c.START <= r["at"] < c.STOP:
                    label = index.pop((r["at"],c.identify(r)),None)
                    if label:
                        tops[label] = max(tops[label],r["yes"])
    c.insist(not index)
    for label, bucket in operator["counts"].items():
        group = independent["anchors"]["inside" if label=="within" else label]
        c.insist((bucket["assets"],bucket["count"],bucket["joint"],bucket["top"]) ==
            (group["assets"],group["reviews"],group["joint_votes"],tops[label]))
        for period, counts in bucket["periods"].items():
            local = independent["windows"][period]["results"]
            c.insist(counts == ({"outside":local["outside_budget"]} if label == "outside" else
                {"later_quote" if k=="unusable" else k:n for k,n in local.items() if k!="outside_budget"}))
    return {"aggregates_agree":True, "operator_coverage_sha256":sha256(op_path.read_bytes()).hexdigest(),
            "source_and_extended_digests_agree":True, "size_counts_agree":True,
            "recorded_vote_maxima_agree":True, "synthetic_checks_passed":checks()}


if __name__ == "__main__":
    c.insist(sys.version_info[:2] == (3,12))
    report = compare()
    saved = HERE / "Comparison.json"
    data = (json.dumps(report,sort_keys=True,indent=2)+"\n").encode()
    if saved.exists():
        c.insist(saved.read_bytes() == data)
    else:
        with saved.open("xb") as f:
            f.write(data)
    print("All count comparisons and synthetic cases passed.")
