"""Recount checks on the two complete six-hour windows before the report repair."""
from pathlib import Path
from common import *
from datetime import datetime, timezone
sys.path.insert(0,str(HERE.parent/'wait_prices'))
import read_block as watch
def count():
    safe()
    old=watch.connect()[0];ref=old.ref
    end=datetime(2026,12,27,16,14,tzinfo=timezone.utc).timestamp()
    start=end-43200
    rows,issues=ref.selection(ref.source(),start,end)
    assert len(rows)==issues.get("candidate_records",0) and set(issues)=={'candidate_records'}
    for prev,next_ in zip(rows,rows[1:]):assert next_.at>=prev.at
    def section(l,r):
        arr=[row for row in rows if l<=row.at<r]
        total=Counter(row.cycle for row in arr)
        unknown=[x for x in arr if x.coin.audit_at is None]
        oversized=[x for x in unknown if 'RugCheck: oversized'in x.coin.notes]
        missing=Counter(x.cycle for x in unknown)
        oversizedonly=Counter(x.cycle for x in oversized)
        opposite=set(x.coin.mint for x in arr if x.coin.audit_at is not None)
        gaps=[l]+[x.at for x in arr]+[r]
        return dict(from_utc=int(l),through_exclusive_utc=int(r),usable=len(arr),market_ids=len({x.coin.mint for x in arr}),
                    cycles=len(total),max_gap=round(max(b-a for a,b in zip(gaps,gaps[1:])),3),missing=len(unknown),
                    no_reports=sum(cnt==missing[i]for i,cnt in total.items()),
                    too_large=len(oversized),only_too_large=sum(cnt==oversizedonly[i]for i,cnt in total.items()),
                    distinct_large=len(set(x.coin.mint for x in oversized)),distinct_large_pools=len(set(x.coin.pair for x in oversized)),
                    also_seen_with_report=len(opposite&set(x.coin.mint for x in oversized)),
                    vote_totals=sorted(Counter(len(x.signals) for x in oversized).items()),
                    risk_gate_yes=sum('MACRO_CHIEF'in x.signals for x in oversized),
                    rug_yes=sum('RUG_GUARD'in x.signals for x in oversized))
    info=[section(start,start+21600),section(start+21600,end)]
    safe()
    dst=HERE/'pre-repair.json'
    b=dump(info)
    if not dst.exists():save(dst,info)
    need(raw(dst)==b)
    print(sha(b),info)
if __name__=='__main__':count()
