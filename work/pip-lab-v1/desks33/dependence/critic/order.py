"""Bounds from archived premarked groups. No reconstruction of individual votes."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json


LAB = Path(__file__).resolve().parents[3]
MANIFEST = "a2ed44fd860a4bca805209c7ce3ed2200f32e5776d38a00d0ce02d0ac41c3c1a"
DOCS = {
    "teams/gate_causes/Plan.md": "7357fa3e34aaefb25fdef6d940bbf09c9d0662b49bc101650350f7704448ecdb",
    "day/README.md": "fb1e5acb737fa78ac171300e9773324c269ec210ac1da8b0843e6d59ce81c763",
}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def group(raw):
    t, q = raw["totals"], raw["quote_state"]
    n = t["rows"]
    require(sum(q.values()) == n, "quoted partition")
    # No default zero in any occupied group. Empty groups are structurally
    # incapable of containing a review, an approval or a quote.
    if not n:
        require(not q and not any(t.values()), "inconsistent empty group")
        return None
    require(t["gate_yes"]+t["gate_no"] == n and t["rug_yes"]+t["rug_no"] == n, "vote totals")
    require(all(type(x) is int and 0 <= x <= n for x in (
        t["first_pool"], t["first_20m"], t["holder_no"], t["seven_plus"],
        t["stored_approvals"], q["verified_full"])), "count missing or inconsistent")
    return t | dict(full=q["verified_full"])


def window(i, record):
    require(record["index" if i < 5 else "period"] == i, "wrong period")
    g = {key: group(item) for key, item in record["counts"].items()}
    all_, rug, seven, ex_holder, ex_gate = (g[k] for k in
        ("all", "rug_yes", "seven", "mandatory_except_holder", "mandatory_except_gate"))
    if all_ is None:
        require(all(entry is None for entry in g.values()), "empty base")
        return None
    require(all((rug, seven, ex_holder)), "unexpected missing stratum")
    require(all_["rug_yes"] == rug["rows"] == rug["rug_yes"], "rug membership")
    require(all_["seven_plus"] == seven["rows"] == seven["seven_plus"] ==
            seven["rug_yes"] == rug["seven_plus"], "seven within rug")
    require(ex_holder["rows"] == ex_holder["seven_plus"] == ex_holder["rug_yes"] ==
            ex_holder["gate_yes"] == all_["gate_yes"], "except-holder membership")
    mandatory = ex_holder["rows"] - ex_holder["holder_no"]
    if ex_gate is None:
        require(mandatory == all_["stored_approvals"] == all_["other_required_yes"] == 0,
                "empty mandatory group")
    else:
        require(mandatory == ex_gate["rows"] == ex_gate["gate_yes"] ==
                all_["other_required_yes"] == ex_gate["other_required_yes"], "all mandatory")
        require(ex_gate["holder_no"] == 0 and
                ex_gate["stored_approvals"] == all_["stored_approvals"], "approval inclusion")
        require(ex_gate["first_pool"] == ex_gate["first_20m"] == 0, "marked mandatory review")

    # Split the nested groups into disjoint strata. Within each disjoint
    # stratum, sharp marginal bounds are max(0,h+v-n) through min(h,v).
    lower = upper = 0
    previous = (0, 0, 0)
    for current in (ex_holder, seven, rug, all_):
        now = current["rows"], current["holder_no"], current["full"]
        n, h, v = (x-y for x, y in zip(now, previous))
        require(0 <= h <= n and 0 <= v <= n, "inconsistent nested margins")
        lower += max(0, h+v-n)
        upper += min(h, v)
        previous = now
    return dict(rows=all_["rows"], first_pool=all_["first_pool"], first_20m=all_["first_20m"],
                mandatory=mandatory, approved=all_["stored_approvals"], verified_full=all_["full"],
                lower=lower, upper=upper)


def proof():
    for name, digest in DOCS.items():
        require(sha256((LAB/name).read_bytes()).hexdigest() == digest, "definitions changed")
    names = [f"gate/window-{i}.json" if i < 5 else f"day/reviews-{i:02d}.json" for i in range(14)]
    data = {name: (LAB/name).read_bytes() for name in names}
    pins = {name: sha256(raw).hexdigest() for name, raw in data.items()}
    require(sha256(json.dumps(pins, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            == MANIFEST, "archived summaries changed")
    totals = Counter()
    windows = []
    for i, raw in enumerate(data.values()):
        result = window(i, json.loads(raw))
        windows.append(result)
        if result is not None:
            totals.update(result)
    require([totals[k] for k in ("rows","first_pool","first_20m","approved","verified_full")]
            == [5073, 419, 822, 11, 83], "day mismatch")
    return dict(windows=windows, totals=dict(totals), empty_windows=windows.count(None),
                mandatory_on_first_pool=0, mandatory_on_first_20m=0,
                approvals_on_first_pool=0, approvals_on_first_20m=0,
                holder_no_among_verified=[totals["lower"], totals["upper"]],
                decision="All mandatory and stored approvals lie outside both marks. The first-pool set is included in the 20-minute set.",
                limit="The marks reset by window. Unmarked reviews are not independent opportunities. The holder bounds use nested margins only, not matched ballots or verified causes, and do not measure trades.")
