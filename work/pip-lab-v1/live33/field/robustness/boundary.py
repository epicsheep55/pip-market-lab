"""Prior synthetic disproof for the twelve-cycle interpretation. Never reads records."""
from coverage import combine
from acceptance import FIRST

def run():
    values = [(3,False),(2,False),(None,True),(0,True),(3,True),(3,False)]
    rows = [dict(cycle=FIRST+i, at=1000+30*i,
                 counts=dict(candidates=3,reports=n,omissions=None if n is None else 3-n,
                             risk_outage=flag,requested=0,complete=0),
                 skipped=3,failed=0,row_counts=dict(approved=0,entered=0),technical_pass=False)
            for i,(n,flag) in enumerate(values)]
    x=combine(rows)
    assert x["omissions_without_outage"] == [FIRST+1]
    assert x["full_reports_with_outage"] == [FIRST+4]
    assert x["first_complete_after_gap"] == [FIRST+4]
    assert x["risk_outage"] == [FIRST+2,FIRST+3,FIRST+4]
    assert [x["totals"][key] for key in ("reports","omissions","unresolved")] == [11,4,3]
    for bad in ([rows[0],rows[0]], rows[:1]+rows[2:], rows[:1]+[dict(rows[1],at=1)]):
        try:
            combine(bad)
        except ValueError:
            continue
        raise AssertionError("duplicate, gap or reversed publication accepted")
    return dict(distinct_coverage_and_outage=True, chronology_failures_refused=3)
