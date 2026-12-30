"""Retrospective diagnostic only. No replacement prices or portfolio outcomes."""
import math
import sys
import json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from check import HERE, panel, sha


def investigate():
    assert sys.version_info[:2] == (3, 12)
    assert sha(panel.BASE / "Daily.parquet") == panel.SHA
    labels = panel.COMPANIES
    con, table = panel.source.open_file()
    try:
        columns = ",".join(f'"{s}"' for s in ["Date"] + labels)
        rows = table.project(columns).filter(
            """"Date" BETWEEN DATE '2015-12-31' AND DATE '2016-12-30'""").order('"Date"').fetchall()
    finally:
        con.close()
    dates = [d for d in panel.source.session_set() if "2015-12-31" <= d <= "2016-12-30"]
    assert [r[0].date().isoformat() for r in rows] == dates and len(dates) == 253
    ratios = {s:rows[-1][i] / rows[0][i] for i,s in enumerate(labels, 1)
              if all(r[i] and r[i] > 0 and math.isfinite(r[i]) for r in rows)}
    ordered = sorted(ratios, key=lambda s: (-ratios[s],s))
    assert ordered[4] == "DHR"
    i = labels.index("DHR") + 1
    moves = [(b[i] / a[i], dates[j], dates[j+1]) for j,(a,b) in enumerate(zip(rows,rows[1:]))]
    ratio, begin, end = max(moves, key=lambda m: abs(m[0]-1))
    assert math.isclose(math.prod(p[0] for p in moves), ratios["DHR"])
    higher = (2.23 + .01)/(2.00 - .01)
    return dict(scope="Post-hoc check on one local signal. No price correction or portfolio inference.",
                hashes={p.name:sha(p) for p in (HERE / "danaher.py", HERE / "DanaherPlan.md",
                                               HERE / "check.py", panel.BASE / "Daily.parquet")},
                dates=[dates[0],dates[-1]], sessions=len(dates),
                dhr_percent=(ratios["DHR"] - 1)*100, largest_interval=[begin,end],
                interval_percent=(ratio-1)*100, excluding_one_interval_percent=(ratios["DHR"]/ratio-1)*100,
                issuer_percent=(2.23/2.00 - 1)*100, issuer_favorable_percent=(higher - 1)*100,
                original_sixth=ordered[5], sixth_percent=(ratios[ordered[5]]-1)*100,
                issuer_favorable_below_sixth=higher < ratios[ordered[5]])


if __name__ == "__main__":
    print(json.dumps(investigate(), indent=2))
