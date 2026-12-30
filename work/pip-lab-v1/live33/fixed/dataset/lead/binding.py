"""Offline release controls. No input paths beyond the local artificial fixtures."""
from copy import deepcopy
from itertools import permutations, product
from pathlib import Path
from runpy import run_path

P = run_path(str(Path(__file__).with_name("probe.py")))
D = P["D"]
receipt, screen, need = D["receipt"], D["screen"], D["need"]
NS = D["SEC"]


def timed(source, case):
    if case == "pair":
        s, legs = P["pair"](source)
    elif case == "refused":
        s, legs = P["failure"](source, "exit", "split_refused", "unsupported route split",
                                ("candidates_present", "bridge"))
    elif case == "expired":
        s, legs = P["failure"](source, "exit", "transfer_expired", "stale or invalid response")
    elif case == "missing":
        s, _ = P["failure"](source, "entry", "preflight", "quote timed out")
        s.update(quote_status="Quote skipped after a failed safety check")
        legs = []
    else:
        raise ValueError("fixture")
    s.update(review_ns=960*NS, published_ns=960*NS, observed_ns=960*NS)
    for event in legs:
        event.update(at_ns=event["at"]*NS,end_ns=event["end"]*NS)
    return s, legs


def fixture(source):
    shared = object()
    rows = [timed(source,k) for k in ("pair","refused","expired")]
    for slot, (s, legs) in enumerate(rows, 1):
        for obj in [s,*legs]:
            obj.update(slot=slot,run=shared)
    return rows


def check():
    swapped = bad_join = valid = 0
    ranks = list(permutations(range(3)))
    for source in ("order","build"):
        rows = fixture(source)
        expected = ["pair","refused","expired"]
        for a,b in product(ranks,repeat=2):
            assembled = [(s,[rows[a[i]][1][0],rows[b[i]][1][1]]) for i,(s,_) in enumerate(rows)]
            got = screen(3,assembled)
            if a == b == ranks[0]:
                need([item["result"] for item in got] == expected)
                for row in got:
                    P["bounded"](row)
                valid += 1
            else:
                need(got is None)
                swapped += 1
        for key, value in (("run",object()),("cycle",778),("published_at",960.001),
                           ("slot",1),("published_ns",960*NS+1),("observed_ns",960*NS+1)):
            batch = deepcopy(rows)
            for obj in [batch[1][0],*batch[1][1]]:
                obj[key]=value
            need(screen(3,batch) is None)
            bad_join += 1
        batch=deepcopy(rows)
        for obj in [batch[1][0],*batch[1][1]]:
            obj["ticket"]=batch[0][0]["ticket"]
        need(screen(3,batch) is None)
        bad_join += 1
        need(screen(3,rows[:-1]) is None and screen(2,rows) is None and screen(3,rows[::-1]) is None)
        bad_join += 3
        empty,_ = timed(source,"missing")
        need(screen(1,[(empty,[])]) is None)  # Original fixture incorrectly called slot two first.
        empty["slot"] = 1
        missing = screen(1,[(empty,[])])
        need(missing[0]["result"] == "missing" and not missing[0]["entry_called"])
        valid += 1
        for i in (0,1):
            s,legs=timed(source,"pair")
            del legs[i]["at_ns"]
            need(receipt(s,legs)==D["invalid"]())
            bad_join += 1
    need(screen(0,[])==[] and screen(False,[]) is None)
    return dict(valid_batches=valid, mismatched_leg_permutations_rejected=swapped,
                missing_clock_or_batch_mismatch_rejected=bad_join, empty_distinguished=True)
