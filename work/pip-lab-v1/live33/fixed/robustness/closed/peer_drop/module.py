"""PIP-487. Reconcile closed, sealed dispatch records without executing study code."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path


STUDY = Path(__file__).resolve().parents[3] / "operator/study"
SEAL = "c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8"
RELEASE = "4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897"
MIN_US, MIN_NS = 2_125_000, 2_125_000_000
METHODS = "ABBABAABABBA"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sealed(path, expected):
    data = path.read_bytes()
    require(sha256(data).hexdigest() == expected, "study provenance changed")
    return data


def indexed(items):
    out = {(row["position"], row["slot"]): row for row in items}
    require(len(out) == len(items) == 36, "missing or repeated slot")
    return out


def run():
    seals = json.loads(sealed(STUDY / "Seals.json", SEAL))
    sealed(STUDY / "release.py", RELEASE)
    observations, detail = (json.loads(sealed(STUDY / "one" / name, seals[name]))
                            for name in ("Observations.json", "Detail.json"))
    cycles = observations["cycles"]
    require([c["position"] for c in cycles] == list(range(1, 13)), "cycle order")
    decisions, measures = indexed(detail["diagnostics"]), indexed(detail["details"])
    reasons, assigned = Counter(), {}
    for cycle in cycles:
        p = cycle["position"]
        require([row["slot"] for row in cycle["rows"]] == [1, 2, 3], "slot order")
        for row in cycle["rows"]:
            key = p, row["slot"]
            reason = decisions[key]["reason"]
            reasons[reason] += 1
            require(row["selected"] is True, "selection gap")
            if reason != "assigned":
                require(reason in ("safety_refused", "repeat") and row["attempt"] is None
                        and row["preflight"] is (False if reason == "safety_refused" else None)
                        and measures[key]["dispatches"] == 0, "unexpected attempt")
                continue
            outcome = row["attempt"]
            method = "order" if METHODS[p-1] == "A" else "build"
            require(row["preflight"] is True and outcome["method"] == method
                    and outcome["event"] == "entry_refused" and measures[key]["dispatches"] == 1,
                    "unexpected assigned result")
            assigned[key] = method

    raw = detail["requests"]
    require(all(type(r[k]) is int for r in raw for k in ("us", "ns", "position", "slot")), "clock type")
    wall = sorted(raw, key=lambda r: r["us"])
    monotonic = sorted(raw, key=lambda r: r["ns"])
    require(wall == monotonic == raw, "clock or recording order differs")
    labels, prices, matched = [], [], set()
    for r in wall:
        p, slot, kind = r["position"], r["slot"], r["kind"]
        c = cycles[p-1]
        require(c["screen_us"] <= r["us"] <= c["review_us"], "dispatch outside screen")
        if kind == "price":
            require(slot == 0 and p not in prices, "duplicate price")
            prices.append(p)
            label = "price"
        else:
            key = p, slot
            require(kind == "entry" and p in prices and key in assigned and key not in matched,
                    "unmatched or repeated dispatch")
            require(measures[key]["begin_ns"] <= r["ns"] <= measures[key]["finish_ns"]
                    <= measures[key]["review_ns"], "dispatch outside attempt")
            matched.add(key)
            label = assigned[key]
        labels.append(f"{p}/{slot}/{label}")
    require(set(assigned) == matched, "missing dispatch")
    require(len(prices) == detail["counts"]["price"] and len(matched) == detail["counts"]["entry"]
            and detail["counts"].get("sale", 0) == 0, "dispatch counts")

    intervals = []
    for i in range(1, len(raw)):
        du = wall[i]["us"] - wall[i-1]["us"]
        dn = monotonic[i]["ns"] - monotonic[i-1]["ns"]
        require(du >= MIN_US and dn >= MIN_NS, "dispatch too close")
        intervals.append(dict(start=labels[i-1], end=labels[i], wall_us=du, mono_ns=dn,
                              wall_margin_us=du-MIN_US, mono_margin_ns=dn-MIN_NS))
    return dict(dispatches=len(raw), prices=prices, order=sum(v == "order" for v in assigned.values()),
                build=sum(v == "build" for v in assigned.values()), reverse=0, reasons=dict(reasons),
                without_price=[p for p in range(1, 13) if p not in prices],
                missing_assignments=len(set(assigned)-matched), intervals=intervals,
                min_wall_us=min(t["wall_us"] for t in intervals),
                min_mono_ns=min(t["mono_ns"] for t in intervals),
                min_wall_margin_us=min(t["wall_margin_us"] for t in intervals),
                min_mono_margin_ns=min(t["mono_margin_ns"] for t in intervals),
                mono_equalities=sum(t["mono_margin_ns"] == 0 for t in intervals))
