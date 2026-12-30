"""Read local secondary-rate evidence and reproduce the frozen proxy. No data collection."""
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def read(name):
    return json.loads((HERE/name).read_bytes())


def checked_receipts():
    end = None
    for stage in ("robots","docs","policy","rates"):
        rec = read(stage+"/Receipt.json")
        assert rec["url"].startswith("https://home.treasury.gov/")
        assert rec["requests"] == 1 and rec["status"] == "retained" and rec["http"] == 200
        assert 0 < rec["bytes"] <= rec["limit"]
        assert rec["facts_sha256"] == sha256((HERE/stage/"Facts.json").read_bytes()).hexdigest()
        timestamps = [datetime.fromisoformat(rec[k]) for k in
                      ("request_start_utc","headers_utc","received_utc","closed_utc")]
        assert timestamps == sorted(timestamps) and (not end or end < timestamps[0])
        end = timestamps[-1]
    assert read("robots/Facts.json")["rules"][:2] == ["User-agent: *","Allow: /"]
    docs = " ".join(read("docs/Facts.json")["instructions"])
    assert "accepts GET requests" in docs and "data=daily_treasury_bill_rates" in docs


def gaps(model, facts):
    # A missing calendar date can play two roles. Keep both terms unpriced.
    altered = deepcopy(facts)
    altered["calendar"].remove("2026-03-18")
    altered["entries"] -= 1
    slots, rates = model["schedule"](altered)
    assert [r["available"] for r in slots] == [False, False] + [True]*7
    for lag in (7,28):
        test = model["account"](slots,rates,4_000_000,lag,100)
        assert test["modeled_terms"] == 7 and test["gaps"] == 2 and test["charges_cents"] == 1400
        for row in test["rows"][:2]:
            assert not row["funded"] and row["ending_cents"] == 4_000_000
            assert row["net_cents"] is None and row["received_cents"] is None
    # A malformed or missing discount affects the pair, never a substitute tenor.
    for replaced in ("3.625", "0", None, "nan", "300.0"):
        altered = deepcopy(facts)
        altered["observations"][0]["fields"]["ROUND_B1_CLOSE_4WK_2"] = replaced
        slots,_ = model["schedule"](altered)
        assert [r["available"] for r in slots] == [False]+[True]*8
    for field in ("observations","calendar"):
        altered=deepcopy(facts)
        altered[field].append(altered[field][0])
        try:
            model["schedule"](altered)
        except ValueError:
            continue
        raise AssertionError("Duplicate date accepted")
    return 8


def verify():
    if (sys.version_info[:2] != (3,12) or not sys.flags.isolated or not sys.flags.no_site
            or not sys.dont_write_bytecode or sys.flags.optimize):
        raise ValueError("Use Python 3.12 -B -I -S")
    pins=read("Release.json")
    for name, value in pins.items():
        path=HERE/name
        assert path.resolve().is_relative_to(HERE)
        assert sha256(path.read_bytes()).hexdigest() == value, name
    owners=read("Owners.json")
    assert len(owners)==3 and {o["id"] for o in owners} == {"costs","reversal","critic"}
    assert len({o["task"] for o in owners})==3 and all(o["file"] in pins for o in owners)
    checked_receipts()
    run = subprocess.run([sys.executable,"-B","-I","-S",str(HERE/"simulate.py")],
                         capture_output=True,timeout=60,check=True)
    assert not run.stderr and len(run.stdout.splitlines()) == 1
    result = json.loads(run.stdout)
    assert json.dumps(result, sort_keys=True,allow_nan=False) == json.dumps(read("Result.json"),sort_keys=True)
    assert result["observed_payments"]==result["observed_purchases"]==result["orders"]==0
    assert result["assumptions"]["known_release_time"] is False
    assert result["cash_control"]==[dict(budget_cents=b,ending_cents=b,net_cents=0) for b in (800,4_000_000)]
    facts=read("rates/Facts.json")
    model=run_path(str(HERE/"simulate.py"))
    critic=run_path(str(HERE/"critic/check.py"))
    timing=run_path(str(HERE/"reversal/check.py"))
    assert timing["check"](result,facts)==9 and critic["check"](result,facts)==72
    mutations=run_path(str(HERE/"critic/tests.py"))["tests"](critic["check"],result,facts)
    assert mutations==27
    exposure = timing["exposure"](facts)
    assert exposure["lag_7"]["between"]==9 and exposure["lag_28"]["before_open"]==9
    assert exposure["unique_ids"] == 18
    mixup = critic["substitution"](facts)
    assert mixup["higher"]==9 and mixup["overcredit_cents"]==1760
    assert critic["first_fee_limit"](facts,7)==(5632,1,-1)
    assert critic["first_fee_limit"](facts,28)==(5617,0,-2)
    net={}
    for case in result["cases"]:
        fee, lag = case["fee_each_cents"],case["lag_days"]
        cash = case["budget_cents"]
        monthly = {}
        for row in case["rows"]:
            assert row["opening_cents"] == cash
            if row["funded"]:
                assert row["reason"] is None
                month = row["maturity"][:7]
                monthly[month]=monthly.get(month,0)+row["net_cents"]
            else:
                assert row["reason"]=="minimum" and row["ending_cents"]==cash
            cash = row["ending_cents"]
        assert case["monthly_gain_cents"] == monthly and case["months_at_target"]==0
        if case["modeled_terms"]:
            best_face=max(row["face_cents"] for row in case["rows"])
            hurdle=case["target_minimum_bps_best_face"]
            required=400_000+2*fee
            assert best_face*(hurdle-1)*28//3_600_000 < required <= best_face*hurdle*28//3_600_000
            net[f"{lag}d_{fee}c"]=case["net_cents"]
        else:
            assert case["target_minimum_bps_best_face"] is None and case["blocked_minimum"]==9
    assert net=={"7d_100c":102380,"28d_100c":102033,"7d_500c":95121,"28d_500c":94777}
    return dict(verified=True, observed_rate_dates=18, term_dates=9, alternatives=8,
                term_rows=72, date_and_rate_stresses=gaps(model,facts), rejected_mutations=mutations,
                exposure=exposure,
                rate_field_check=mixup, modeled_gain_cents=net, orders=0)


if __name__=="__main__":
    print(json.dumps(verify(), sort_keys=True,allow_nan=False))
