"""Additional timing check. All numbers integer USD. Independent of challenge/timing.py."""
from functools import cache
from pathlib import Path
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parent


@cache
def maximum(discount=0, hours=None, cost=90):
    # State key is the number of additional active merchants. At a fixed key,
    # greater cash allows every choice available at a lower cash balance.
    state = {0:(7275+discount, ())}
    for month in range(2, 13):
        future = {}
        for active, (opening, purchases) in state.items():
            capacity = (opening-5000)//cost
            if hours is not None:
                capacity = min(capacity, 4*(hours-10)-active)
            if (13-month)*41 < cost:
                capacity = 0  # Every such new purchase loses cash by the horizon.
            for new in range(capacity+1):
                remaining = opening - new*cost
                assert remaining >= 5000
                end = remaining + 275 + 41*(active+new)
                if active+new not in future or future[active+new][0] < end:
                    future[active+new] = (end, purchases + (new,))
        state = future
    cash, additions = max(state.values())
    assert cash == 10300+discount+sum(n*(41*(11-i)-cost) for i,n in enumerate(additions))
    return dict(price=30000-discount,cap_hours=hours,cost=cost,cash12=cash,
                additions_month2_to12=additions,active_added=sum(additions),
                monthly_hours_at_end=10+sum(additions)/4)


if __name__ == "__main__":
    assert sys.version_info[:2] == (3,12)
    low, high = 0, 1000
    assert maximum()["cash12"] == 82905 and maximum(cost=93)["cash12"] == 75231
    assert maximum(high)["cash12"] >= 88000
    # More opening cash can exactly replay the smaller-budget strategy.
    while high-low > 1:
        mid = (low+high)//2
        if maximum(mid)["cash12"] >= 88000:
            high = mid
        else:
            low = mid
    outcome = dict(at_price=maximum(),higher_cost=maximum(cost=93),
                   max_failing_discount=low, at_fail=maximum(low),
                   min_passing_discount=high, at_pass=maximum(high),
                   capacity_40=maximum(hours=40),capacity_80=maximum(hours=80))
    (ROOT/"TimeBounds.json").write_text(json.dumps(outcome,indent=2)+"\n",encoding="utf-8")
    hashes = {f:hashlib.sha256((ROOT/f).read_bytes()).hexdigest()
              for f in ("TimingPlan.md","timing_bound.py","TimeBounds.json")}
    (ROOT/"TimeReceipt.json").write_text(json.dumps(hashes,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(outcome))
