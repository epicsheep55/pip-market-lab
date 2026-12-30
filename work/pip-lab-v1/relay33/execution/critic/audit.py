"""PIP-449. Can the old stop hour fall inside the frozen switched exposure?

Only archived diagnostic verdicts, nominations and purchase dispositions.
No switched sales ledger, new prices, simulated cash or new trade credit.
"""
import csv
from datetime import datetime, timedelta
from hashlib import sha256
import io
import json
from pathlib import Path

LAB = Path(__file__).resolve().parents[3]


def read(name, pin):
    raw = (LAB / name).read_bytes()
    assert sha256(raw).hexdigest() == pin
    return raw


def stamp(value):
    return value.strftime("%Y-%m-%dT%H:%MZ")


def check():
    evidence = json.loads(read("progress50/evidence/round61/Audit.json",
        "669c9501990d4dd2207256c3b4d382bfefe6ad9797d410d14868040525651d4a"))
    diag = json.loads(read("progress50/execution/round62/Results.json",
        "c22edecaf45dcda2e3a00dc9404068748b9c9b2254d8ff766b07383b9d9b5793"))
    release = json.loads(read("relay128/ideas/Result.json",
        "9bddd56f5e683317c2ffa940a168661cac9bae0c13c821f2c3a12a880089f974"))
    assert diag["task"] == "PIP-434" and release["id"] == "PIP-440"
    assert release["hold_hours"] == [24,72] and release["entry_delay_hours"] == 1
    assert release["fees"] == [0,200] and release["missing"] == 0

    def archived(name):
        return read("relay128/ideas/"+name, release["files"][name])

    plan = archived("Plan.md").decode("utf-8")
    assert "72 hours if and only if the count is seven" in plan
    receipt = json.loads(archived("critic/Receipt.json"))
    assert receipt["files"]["Reviews.csv"] == release["files"]["critic/Reviews.csv"]
    d = datetime.fromisoformat(diag["decision"])
    assert stamp(d) == "2025-10-08T18:00Z"
    hour = timedelta(hours=1)
    entry = d + hour
    split = datetime.fromisoformat(diag["first_stop_verdict_difference"])
    assert split-entry == 50*hour and diag["prior_common_hold_hours"] == 50
    assert datetime.fromisoformat(diag["earliest_sizing_price_difference"]) == d-hour
    assert datetime.fromisoformat(diag["first_held_bar_price_difference"]) == entry
    assert entry+24*hour < split < entry+72*hour
    assert split.hour % 6 != 0 and entry.hour % 6 != 0
    # Two distinct times have the same name and selected hold. Only one bought.
    clocks = (stamp(d), stamp(d+6*hour))
    def selected(name, keys):
        chosen = {}
        for r in csv.DictReader(io.StringIO(archived(name).decode("utf-8-sig")), strict=True):
            if r["decision"] not in clocks:
                continue
            key = tuple(r[k] for k in keys)
            assert key not in chosen
            chosen[key] = r
        return chosen

    schedule = selected("breadth/Schedule.csv", ("feed","decision"))
    disposition = selected("critic/Reviews.csv", ("window","feed","micro","decision"))
    assert len(schedule) == 4 and len(disposition) == 8
    for fee in ("0","200"):
        earlier = evidence["assessments"]["regimes"]["full|"+fee]["differences"]["path_at_common_choice"]["first"]
        assert earlier["decision"] == stamp(d)
        for feed, reason in (("kucoin","time"), ("binance","stop")):
            old = earlier[feed]
            assert old["symbol"] == diag["nomination"][feed]["winner"] == "ZEC"
            assert old["entry"] == stamp(entry)
            assert old["exit"] == diag["feeds"][feed]["exit_utc"]
            assert old["reason"] == diag["feeds"][feed]["reason"] == reason
            assert old["exit"] == stamp(split if reason == "stop" else entry + 72*hour)
            assert diag["nomination"][feed]["positive_day"] == 7
            for clock, status in zip(clocks, ("bought","busy"), strict=True):
                rule = schedule[feed,clock]
                actual = disposition["full",feed,fee,clock]
                assert rule["symbol"] == actual["symbol"] == "ZEC"
                assert (rule["rising"],rule["hours"]) == ("7","72")
                assert actual["status"] == status

    return {"decision_utc":stamp(d), "entry_utc":stamp(entry), "split_utc":stamp(split),
            "hours_after_entry":50, "selected_hours":72, "hours_before_expiry":22,
            "full_purchases":4, "restart_applicable":False, "neighbor_utc":clocks[1],
            "neighbor_busy":4, "would_cover_at_24h":False,
            "finding":"The exact purchased review spans the old split. The following identical nomination was busy.",
            "limit":"Clocks establish exposure eligibility only. Verify actual exits separately.",
            "fresh_sale_credit":0}


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
