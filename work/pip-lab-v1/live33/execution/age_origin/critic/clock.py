"""PIP-461. Bounded wall-clock counterexample. Offsets from the same synthetic epoch."""
import json
from pathlib import Path
import runpy


A = runpy.run_path(str(Path(__file__).resolve().with_name("audit.py")))
MS = 1_000_000  # nanoseconds per millisecond


def schedule(backstep, reported_age=7):
    # Elapsed time in integer milliseconds. The server and local clock agree initially.
    # One local wall adjustment occurs after dispatch and before the first headers.
    # The independent monotonic clock and the server continue normally.
    dispatch = 0
    entry_headers = 250-backstep
    sale_dispatch = 2100-backstep
    sale_headers = 2350-backstep
    done = 2600-backstep
    def leg(received, date, age):
        date_age = received-date
        assert -5000 <= date_age <= 8000 and 0 <= age <= 8
        indicated = max(age*1000,date_age)
        assert indicated+250 <= 8000  # through EOF
        return received-indicated
    buy_origin = leg(entry_headers,-7000,reported_age)
    sell_origin = leg(sale_headers,2000,0)
    assert dispatch-buy_origin <= 8000+backstep-250-250
    return (dispatch,sale_dispatch,done,buy_origin,sell_origin)


def check():
    proof = A["clock_rules"]()
    def problem(buy,sale,now):
        return proof(buy*MS,sale*MS,now*MS)
    # Date is whole seconds. Unshifted server-side Date ages are 7.25 s and .35 s.
    # Both fit the corresponding integer Age bins, even at the actual arrival times.
    assert 7000 <= 250-(-7000) < 8000 and 0 <= 2350-2000 < 1000
    stable = schedule(0)
    assert stable == (0,2100,2600,-7000,2000)
    assert schedule(1250)[3] == -8000
    buy,sale,done,proxy,sale_proxy = schedule(1750)
    assert (buy,sale,done,proxy,sale_proxy) == (0,350,850,-8500,600)
    assert buy <= sale <= done <= buy+12000
    assert problem(buy,sale,done) == ""
    assert problem(buy,sale,59750) == ""
    assert problem(buy,sale,60000) == ""
    assert problem(buy,sale,60250) == "Entry quote expired or missing"
    # Same physical review instant with no rollback would be 61.5 s after dispatch.
    assert problem(stable[0],stable[1],61500) == "Entry quote expired or missing"
    # Hypothetical display comparison only. Dispatch stamps are never rewritten.
    assert 59750-proxy == 68250
    assert schedule(1750,reported_age=0)[3] == -7000  # Date alone
    rejected = schedule(2250)
    assert rejected[1] < rejected[0]
    assert problem(*rejected[:3]) == "Entry and exit quotes do not belong to one check"
    return dict(backward_wall_step_ms=1750,stable_proxy_lead_ms=7000,
                shifted_proxy_lead_ms=buy-proxy,dispatch_gap_wall_ms=sale-buy,
                dispatch_gap_elapsed_ms=2100,review_wall_age_ms=59750,
                review_elapsed_ms=61500,review_http_proxy_age_ms=59750-proxy,
                proof_at_review="no quote problem",larger_step_reverses_order=True,
                market_age=None,approval_granted=False,
                limit="A local wall step changes the apparent age. HTTP metadata cannot date the market observation.")


if __name__ == "__main__":
    print(json.dumps(check(),sort_keys=True))
