"""Preserve twelve preassigned positions. Never select a replacement batch."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path


ROOT = Path(__file__).resolve().parents[3]
GATE = "live33/evidence_gate/gate.py"
SOURCES = {
    GATE: "4e1f6fb70cc85fe2527f1a83d2004cd5bfb935ef5c655ae612aca847662a88c9",
    "live33/evidence_gate/controls/constraints.py":
        "f712f1f27209ae11cb6b5180a7e180144270e864d788019abf05baa4108b3643",
}
for path, digest in SOURCES.items():
    if sha256((ROOT / path).read_bytes()).hexdigest() != digest:
        raise ValueError("changed diagnostic " + path)
_assess = run_path(str(ROOT / GATE))["assess"]
KINDS = ("observed", "zero_candidates", "empty", "missing", "invalid")


def preserve(slots):
    """Trust only the caller's externally established slot order, never infer it."""
    if type(slots) is not list or len(slots) != 12:
        raise ValueError("twelve explicit scheduled positions required")
    counts = dict.fromkeys(KINDS, 0)
    states = []
    passes = 0
    for index, row in enumerate(slots, 1):
        if (type(row) is not dict or any(type(k) is not str for k in row)
                or row.keys() != {"slot", "kind", "batch"}
                or type(row["slot"]) is not int or row["slot"] != index
                or type(row["kind"]) is not str or row["kind"] not in KINDS):
            raise ValueError(f"invalid position {index}")
        kind, batch = row["kind"], row["batch"]
        if kind in ("observed", "zero_candidates"):
            result = _assess(batch)
            if result["state"] == "invalid" or (batch["candidates"] == 0) != (kind == "zero_candidates"):
                raise ValueError(f"conflicting aggregate at position {index}")
            states.append(result["state"])
            passes += int(result["technical_pass"])
        else:
            if batch is not None:
                raise ValueError(f"unexpected aggregate at position {index}")
            states.append(kind)
        counts[kind] += 1
    return dict(first=states[0], states=states, passes=passes, **counts, total=12)


def proof():
    checks = 0

    def require(ok, label):
        nonlocal checks
        if not ok:
            raise ValueError(label)
        checks += 1

    def reject(rows):
        try:
            preserve(rows)
        except ValueError:
            require(True, "refused")
        else:
            raise ValueError("invalid synthetic schedule survived")

    good = dict(candidates=1, reports=1, omissions=0, requested=1, complete=1,
                now_ms=100000, fresh_until_ms=100000, workers=12, risk_outage=False, holds=0)
    zero = dict(good, candidates=0, reports=0, requested=0, complete=0, fresh_until_ms=0)
    rows = [dict(slot=i, kind="observed", batch=good.copy()) for i in range(1, 13)]
    require(preserve(rows)["passes"] == 12, "matching totals are not duplicate slot IDs")
    for k in ("missing", "empty", "invalid", "zero_candidates"):
        start = dict(slot=1, kind=k, batch=zero if k == "zero_candidates" else None)
        result = preserve([start, *rows[1:]])
        first = "no_candidates" if k == "zero_candidates" else k
        require(result == dict(first=first, states=[first] + ["pass"] * 11,
                               passes=11, total=12, **{name: 11 if name == "observed" else int(name == k)
                                                      for name in KINDS}), "slot one replacement")

    for pos in range(12):
        changed = rows.copy()
        changed[pos] = dict(rows[pos], kind="missing", batch=None)
        report = preserve(changed)
        require(report["states"][pos] == "missing" and report["first"] == report["states"][0]
                and report["passes"] == 11 and report["total"] == 12, "lost missing position")
        reject(rows[:pos] + rows[pos + 1:])
        reject(rows[:pos] + rows[pos + 1:] + [dict(rows[-1], slot=13)])
    for batch, state in ((dict(good, fresh_until_ms=99999), "expired"),
                         (dict(good, holds=1), "blocked"),
                         (dict(good, reports=0, omissions=1), "no_reports")):
        result = preserve([dict(rows[0], batch=batch), *rows[1:]])
        require(result["first"] == state and result["passes"] == 11, "diagnostic altered")
    for bad in (None, tuple(rows), rows + rows[:1], rows[:1] + rows[:-1],
                [rows[1], rows[0], *rows[2:]]):
        reject(bad)
    for change in (dict(slot=True), dict(slot=1.0), dict(slot="1"), dict(kind=[]),
                   dict(kind="pass"), dict(extra=0), dict(batch=None), dict(batch=zero),
                   dict(batch=dict(good, candidates=True)), dict(kind="zero_candidates"),
                   dict(kind="empty"), dict(kind="missing"), dict(kind="invalid")):
        reject([dict(rows[0], **change), *rows[1:]])
    for key in rows[0]:
        reject([{k: v for k, v in rows[0].items() if k != key}, *rows[1:]])
    return {
        "checks": checks,
        "decision": "Retain all twelve scheduled positions. Position one always supplies the first state.",
        "disproof": "Eleven later passes cannot replace a missing, invalid, empty or zero-candidate first position.",
        "next_test": "Require independent evidence of installation and schedule linkage before interpreting any actual sequence.",
        "limits": "Only normalized synthetic positions. Identical aggregate values neither identify a cycle nor prove that two cycles were distinct.",
    }
