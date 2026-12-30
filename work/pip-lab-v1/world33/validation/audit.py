"""Read-only reconciliation of two supplied inventories and separate fictional dates."""
from collections import Counter
from datetime import date, timedelta
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE=Path(__file__).resolve().parent
API=runpy.run_path(str(HERE/"sessions.py"))
CUTOFF="2026-12-30T15:36:22Z"
INPUTS=(("dataset","US","us_directory",8852),("opportunity","IL","openfigi_xtae",537))


def inventories():
    output={}
    for team,country,source,count in INPUTS:
        root=HERE.parent/team/"first"
        receipt=json.loads((root/"source.json").read_bytes())
        raw=(root/"rows.jsonl").read_bytes()
        sha=sha256(raw).hexdigest()
        assert receipt["source"]==source and receipt["rows"]==count
        assert sha==receipt["hashes"]["rows.jsonl"]
        seen,states,labels=Counter(),Counter(),Counter()
        for line in raw.splitlines():
            row=json.loads(line)
            assert row["source"]==source and row["country"]==country
            assert row["price_kind"]=="none" and row["price"] is None and row["asof"] is None
            result=API["assess"](row,CUTOFF,retrieved_utc=receipt["retrieved_utc"])
            assert not result["realtime"] and not result["feed_time_known"]
            assert not result["close_eligible"] and result["lag_sessions"] is None
            seen[row["venue"]]+=1
            states[result["state"]]+=1
            labels[result["latest"] or "unsupported_venue"]+=1
        assert states=={"missing_price":count}
        output[source]=dict(country=country,status=receipt["status"],retrieved_utc=receipt["retrieved_utc"],
                            scheduled_comparator=API["latest"](country,CUTOFF),inventory_rows=count,
                            states=dict(states),close_eligible=0,venues=dict(seen),
                            comparator_only=dict(labels),normalized_sha256=sha)
    return dict(cutoff_utc=CUTOFF,sources=output)


def references():
    """Reconcile the declared inference without treating any reference as a quote."""
    folder=HERE.parent/"dataset/history"
    receipt=json.loads((folder/"source.json").read_bytes())
    raw=(folder/"rows.jsonl").read_bytes()
    sha=sha256(raw).hexdigest()
    assert sha==receipt["hashes"]["rows.jsonl"] and receipt["source"]=="sec_ftd"
    states,basis,dates=Counter(),Counter(),Counter()
    prior=0
    outside=0
    last=date.fromisoformat(API["latest"]("US",CUTOFF))
    for line in raw.splitlines():
        r=json.loads(line)
        assert r["country"]=="US" and r["date_basis"]=="inferred_previous_us_session"
        verdict=API["assess"](r,CUTOFF,retrieved_utc=receipt["retrieved_utc"])
        assert not verdict["realtime"] and not verdict["close_eligible"]
        states[verdict["state"]]+=1
        if r["price"] is None:
            assert r["price_kind"]=="none" and r["asof"] is None
            continue
        assert r["price_kind"]==verdict["state"]=="reference"
        # Noon UTC precedes every US regular opening in this interval.
        d=date.fromisoformat(r["settlement_date"])
        inferred=API["latest"]("US",d.isoformat()+"T12:00:00Z")
        assert inferred==r["asof"]
        day=date.fromisoformat(inferred)
        dates[day]+=1
        basis["calendar_previous" if day==d-timedelta(days=1) else "crosses_closure"]+=1
        outside+=int(verdict["latest"] is None)
        if r["prior"] is None:
            continue
        before=r["prior_settlement_date"]
        assert API["latest"]("US",before+"T12:00:00Z")==r["prior_asof"]
        assert API["latest"]("US",inferred+"T12:00:00Z")==r["prior_asof"]
        prior+=1
    assert sum(states.values())==receipt["rows"]==3531
    assert states==dict(reference=3517,missing_price=14)
    assert basis==dict(calendar_previous=1130,crosses_closure=2387)
    ages=[(date(2026,12,30)-day).days for day in dates]
    lags=[API["_gap"]("US",day,last) for day in dates]
    return dict(source=receipt["source"],normalized_sha256=sha,
                retrieved_utc=receipt["retrieved_utc"],cutoff_utc=CUTOFF,
                total=receipt["rows"],states=dict(states),date_convention=dict(basis),
                first_effective=min(dates).isoformat(),last_effective=max(dates).isoformat(),
                scheduled_comparator=last.isoformat(),inferred_prior_adjacent=prior,
                priced_outside_supported_venues=outside,close_eligible=0,
                us_schedule_lag_range=[min(lags),max(lags)],calendar_days_range=[min(ages),max(ages)])


def schedule():
    counts={}
    for country in ("US","IL"):
        modes=Counter()
        q=[0,0,0,0]
        for delta in range(365):
            d=date(2026,1,1)+timedelta(days=delta)
            entry=API["session"](country,d.isoformat())
            if entry:
                modes[entry["session_kind"]]+=1
                q[(d.month-1)//3]+=1
        counts[country]=dict(total=sum(q),by_quarter=q,schedule_type=dict(modes))
    assert counts["IL"]["by_quarter"]==[62,57,61,64]
    assert counts["US"]["by_quarter"]==[61,62,64,64]
    return counts


def synthetic():
    assessed=API["assess"]
    cases={}
    def add(tag,base,asof,received,state,*,lag=None,age=None,allowed=False,feed=None,prior="unknown"):
        v=assessed(base,asof,retrieved_utc=received,feed_utc=feed)
        assert v["state"]==state and v["lag_sessions"]==lag and not v["realtime"],(tag,v)
        assert v["close_eligible"] is allowed and v["prior_state"]==prior,(tag,v)
        if age is not None:
            assert v["calendar_days"]==age
        cases[tag]={k:v[k] for k in ("state","calendar_days","lag_sessions","latest","close_eligible",
                                     "prior_state","feed_time_known","retrieval_known")}
    us=dict(symbol="TEST",country="US",venue="XNAS",currency="USD",kind="common",
            price_kind="close",price="1.00",asof="2026-11-25")
    il=dict(us,country="IL",venue="XTAE",currency="ILS",asof="2026-09-17")
    us_receipt="2026-11-25T21:01:00Z"
    il_receipt="2026-09-17T14:31:00Z"
    add("holiday_age",us,"2026-11-27T17:59:59Z",us_receipt,"latest_close",lag=0,age=2,allowed=True)
    add("next_short_end",us,"2026-11-27T18:00:00Z",us_receipt,"stale_close",lag=1,age=2)
    add("extended_gap",il,"2026-09-22T14:29:59Z",il_receipt,"latest_close",lag=0,age=5,allowed=True)
    add("first_later_end",il,"2026-09-22T14:30:00Z",il_receipt,"stale_close",lag=1,age=5)
    add("settlement_only",dict(il,asof="2026-09-18"),"2026-09-22T14:30:00Z",
        "2026-09-22T09:00:00Z","non_session")
    add("late_retrieval",us,"2026-11-25T20:00:00Z",us_receipt,"future_retrieval")
    add("unverified_retrieval",us,us_receipt,None,"latest_close",lag=0)
    add("feed_ahead",us,us_receipt,us_receipt,"future_feed",feed="2026-11-25T21:02:00Z")
    add("premature",us,us_receipt,us_receipt,"before_close",feed="2026-11-25T19:50:00Z")
    add("wrong_currency",dict(il,currency="USD"),il_receipt,il_receipt,"unsupported")
    add("not_equity",dict(il,kind="fund"),il_receipt,il_receipt,"unsupported")
    add("holding_not_close",dict(il,kind="fund",price_kind="holding"),il_receipt,il_receipt,"holding")
    add("reference_not_close",dict(us,price_kind="reference"),us_receipt,us_receipt,"reference")
    add("unknown_feed",dict(us,price_kind="delayed"),us_receipt,us_receipt,"undated_feed")
    add("known_delayed",dict(us,price_kind="delayed"),us_receipt,us_receipt,"delayed",
        feed="2026-11-25T20:44:00Z")
    add("crossed_market",dict(us,venue="XTAE"),us_receipt,us_receipt,"unsupported")
    add("no_local_series",dict(us,venue="TXSE"),us_receipt,us_receipt,"unsupported")
    for name,d,expected in (("prior_session","2026-11-25","adjacent_date"),
                            ("prior_holiday","2026-11-26","unverified"),
                            ("prior_missing",None,"unverified"),
                            ("prior_gap","2026-11-24","unverified")):
        t="2026-11-27T18:01:00Z"
        add(name,dict(us,asof="2026-11-27",prior="0.90",prior_asof=d),t,t,
            "latest_close",lag=0,allowed=True,prior=expected)
    return cases


def verify():
    return dict(observed=inventories(),references=references(),scheduled=schedule(),synthetic=synthetic())


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True,allow_nan=False))
