"""Source, dates and sizing preflight only. No price arithmetic or portfolio scoring."""
from datetime import date, timedelta
from fractions import Fraction as F
from hashlib import sha256
from itertools import combinations
from pathlib import Path
import json
import re

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
PINS = "4bf2daea8b919dc0ceac35648f2f4b5280ae66e96c077c092c23f6703793df8e"
CAL = "teams/stock_daily/calendar_check/"
FUNDS = "XLB XLE XLF XLI XLK XLP XLU XLV XLY".split()


def sessions():
    # Read only the earlier fixed dates of Good Friday as text. No calendar code imported.
    old = (LAB/CAL/"test_sessions.py").read_text("utf8")
    fridays = re.search(r'_GOOD_FRIDAYS = """(.*?)"""', old, re.S)[1].split()
    assert len(fridays) == 32
    special = {"2001-09-11","2001-09-12","2001-09-13","2001-09-14","2004-06-11",
               "2007-01-02","2012-10-29","2012-10-30","2018-12-05","2025-01-09"}
    for y in range(1995,2027):
        closed = {date.fromisoformat(f"{y}-{fridays[y-1995]}")}
        for mo, day in [(7,4),(12,25)] + ([(6,19)] if y>=2022 else []):
            holiday = date(y,mo,day)
            closed.add(holiday + timedelta(days={5:-1,6:1}.get(holiday.weekday(),0)))
        d = date(y,1,1)
        while d.year == y:
            wk, m, n = d.weekday(), d.month, d.day
            # Saturday New Year never removes the previous Friday.
            fixed = m == 1 and (n == 1 or (n == 2 and wk == 0))
            monday = wk == 0 and (((m == 1 and y >= 1998) or m == 2) and 15 <= n <= 21
                                  or (m == 5 and n >= 25) or (m == 9 and n <= 7))
            thanksgiving = m == 11 and wk == 3 and 22 <= n <= 28
            if wk < 5 and not (fixed or monday or thanksgiving or d in closed or str(d) in special):
                yield str(d)
            d += timedelta(days=1)


def windows(days):
    result = []
    for m in range(126):
        period = f"{2016 + m//12:04}-{1 + m%12:02}"
        indices = [i for i,d in enumerate(days) if d.startswith(period+"-")]
        i = indices[0]
        observed = days[i-253:i]
        assert len(observed) == 253 and len(indices) >= 4
        assert observed[-1] < days[i] < days[i+3] <= days[indices[-1]]
        assert days[i-1][:7] != period and days[indices[-1]+1][:7] != period
        result.append(dict(month=period,baseline=observed[0],change_start=observed[1],
                           cutoff=observed[-1],first=days[i],fourth=days[i+3],
                           final=days[indices[-1]],count=len(indices)))
    assert all(r["final"] == s["cutoff"] for r,s in zip(result,result[1:]))
    return result


def funding():
    # Static no-sale launch only, total demand equals entire balance.
    # Subsequent tickets depend on unobserved positions and prices.
    for count in (1,4,9):
        assert F(8,count) < 25
        for budget, fee, bp, floor in [(40000,1,5,25),(40000,1,20,25),(8,0,5,F(1,4))]:
            rate = F(bp,10000)
            request = F(budget,count)
            assert request >= floor
            funded = (request-fee)/(1+rate)
            assert funded > 0 and count*(funded*(1+rate)+fee) == budget
            assert funded*(1-rate)-fee > 0  # exit at the identical hypothetical mark
    return dict(primary_8="inactive",primary_40000="launch feasible",artificial_8="launch feasible")


def check():
    if not __debug__:
        raise RuntimeError("Requires assertions")
    manifest = (HERE/"Inputs.json").read_bytes()
    assert sha256(manifest).hexdigest() == PINS
    pins = json.loads(manifest)
    for fn, digest in pins.items():
        assert sha256((LAB/fn).read_bytes()).hexdigest() == digest, fn
    source = json.loads((LAB/"multi_asset/Source.json").read_bytes())
    assert source["plan"] == pins["multi_asset/Source.md"]
    assert source["daily_sha256"] == pins["multi_asset/Adjusted.csv"]
    old = json.loads((LAB/CAL/"Calendar.json").read_bytes())
    assert old["files"]["test_sessions.py"] == pins[CAL+"test_sessions.py"]
    expected = list(sessions())
    assert len(expected) == old["sessions"] == 8053
    assert sha256(("\n".join(expected)+"\n").encode()).hexdigest() == old["session_yyyy_mm_dd_lf_sha256"]
    with (LAB/"multi_asset/Adjusted.csv").open("rb") as f:
        labels = f.readline().decode("ascii").strip().split(",")
        assert labels == ["Date"] + source["symbols"] and len(set(labels)) == 25
        assert [s for s in labels if s.startswith("XL")] == FUNDS and "SPY" in labels
        days = []
        for line in f:
            assert line[10:11] == b","
            days.append(line[:10].decode("ascii"))
    assert days == [d for d in expected if "2014-12-31" <= d <= "2026-07-17"]
    assert len(days) == source["sessions"] == 2902
    assert len(set(combinations(FUNDS,4))) == 126
    rows = windows(days)
    assert sum(r["count"] for r in rows) == 2637
    assert rows[0]["baseline"] == "2014-12-31" and rows[-1]["final"] == "2026-06-30"
    assert rows[60]["month"] == "2021-01"
    # PIP-233 requires 253 closes as of the PENULTIMATE session.
    assert days[252] == "2015-12-31" and days[251] == "2015-12-30"
    assert days[days.index(rows[0]["final"])-1] == "2016-01-28"
    return dict(sessions=len(days),active_sessions=2637,sector_count=len(FUNDS),baskets=126,
                months=len(rows),first=rows[0],restart=rows[60],last=rows[-1],
                timing_sha256=sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest(),
                shared_pip233_months=len(rows)-1,launch=funding())


if __name__ == "__main__":
    print(json.dumps(check(),indent=2))
