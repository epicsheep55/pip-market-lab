"""Independent tally of the twelve sealed public screens. No other input files."""
from decimal import Decimal
import json
from pathlib import Path


SCREENS = Path(__file__).resolve().parents[3] / "operator/screens"
CYCLES = tuple(range(17738, 17750))
DATES = (
    "1798599990.5401664", "1798600014.6958945", "1798600047.0150702",
    "1798600072.1856709", "1798600104.7656982", "1798600135.0986235",
    "1798600164.1769052", "1798600204.5410335", "1798600226.3842812",
    "1798600257.8553782", "1798600282.5770564", "1798600313.0694726",
)
# Field-for-field transcription of the first public screen seen before the seal.
FIRST = {
    "cycle": 17738, "at": Decimal("1798599990.5401664"), "failed": 0, "skipped": 3,
    "gate": "no_checks", "state": "safety_skipped", "label_totals": {"safety": 3},
    "price_marks": True, "projected": True, "quote_health": False, "technical_pass": False,
    "counts": {"candidates": 3, "complete": 0, "fresh_until_ms": 0, "holds": 0,
               "now_ms": 1798599991830, "omissions": 0, "reports": 3, "requested": 0,
               "risk_outage": False, "workers": 12},
    "row_counts": {"MACRO_CHIEF": 0, "MIGRATION": 3, "RUG_GUARD": 0, "approved": 0,
                   "ballots": 36, "entered": 0, "matched": 3, "maximum_yes": 1, "reference": 3},
}


def _check(ok, reason):
    if not ok:
        raise ValueError(reason)


def _same(a, b):
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    return a == b


def run():
    rows = [json.loads((SCREENS / f"{cycle}.json").read_text(encoding="utf-8-sig"),
                       parse_float=Decimal) for cycle in CYCLES]
    _check(_same(rows[0], FIRST), "first screen changed")
    stamps = [row["at"] for row in rows]
    _check(all(type(t) is Decimal and t.is_finite() for t in stamps)
           and stamps == sorted(set(stamps)) and tuple(map(str, stamps)) == DATES, "publication sequence")
    counts = dict(candidates=0, reports=0, omissions=0)
    partial, no_report, outages, runs = [], [], [], []
    by_cycle = {}
    for expected, row in zip(CYCLES, rows, strict=True):
        cycle, data, check = row["cycle"], row["counts"], row["row_counts"]
        _check(type(cycle) is int and cycle == expected, "cycle sequence")
        _check(all(type(data[k]) is int and data[k] >= 0 for k in counts), "invalid count")
        n, r = data["candidates"], data["reports"]
        _check(n == r + data["omissions"] == check["reference"] == check["matched"]
               and n > 0 and 12 * n == check["ballots"], "row reconciliation")
        _check(type(data["risk_outage"]) is bool, "invalid outage marker")
        by_cycle[cycle] = data
        for k in counts:
            counts[k] += data[k]
        if data["risk_outage"]:
            outages.append(cycle)
        if not r:
            no_report.append(cycle)
        elif r < n:
            partial.append(cycle)
        elif runs and runs[-1][-1] == cycle - 1:
            runs[-1].append(cycle)
        else:
            runs.append([cycle])
    _check(counts["candidates"] == counts["reports"] + counts["omissions"], "packet reconciliation")
    last_gap = max(partial + no_report, default=None)
    tail = [c for c in CYCLES if last_gap is not None and c > last_gap]
    after = dict(cycles=tail, candidates=sum(by_cycle[c]["candidates"] for c in tail),
                 reports=sum(by_cycle[c]["reports"] for c in tail))
    return dict(cycles=list(CYCLES), dates=list(map(str, stamps)), first_unchanged=True, **counts,
                partial=partial, no_report=no_report, risk_outage=outages, full_runs=runs,
                after_gap=after, covered_through_end=bool(tail) and runs[-1] == tail)
