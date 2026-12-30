"""Separate upper bound from historical coverage metadata only."""
from hashlib import sha256
from pathlib import Path
import json

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[3]


def check():
    if not __debug__:
        raise RuntimeError("Requires assertions")
    pins = (HERE/"Inputs.json").read_bytes()
    assert sha256(pins).hexdigest()=="c8173dd621e9ab6e163e67d77ffb1bb45a841f94e8cf0f61790a00b1a4725b94"
    inputs = json.loads(pins)
    blob = (HERE/"Coverage.json").read_bytes()
    assert sha256(blob).hexdigest()=="fedb074e31be344846f3dd8fe42999eed9f34f5b539ece12e9b02f83e8e98678"
    first = json.loads(blob)["first_seen"]

    def read(fn):
        data = (LAB/fn).read_bytes()
        assert sha256(data).hexdigest()==inputs[fn]
        return json.loads(data)

    whole = read("teams/us_actions/discrete/Coverage.json")
    verify = read("teams/us_actions/Verified.json")
    assert verify["file_hashes"]["discrete/Coverage.json"]==inputs["teams/us_actions/discrete/Coverage.json"]
    wide = read("teams/historical_membership/Coverage.json")
    assert wide["companies"]==128 and wide["sessions"]==2902
    assert wide["last_date_counts"]=={"2026-07-17":128}
    assert whole["last_common_date"]=="2026-12-24"
    assert max(wide["last_date_counts"]) < whole["last_common_date"] < first[:10]
    assert whole["complete_sessions"]==297 and whole["incomplete_sessions"]==2718
    assert whole["required_closes"]-whole["accepted_closes"]==8152
    return dict(earliest_receipt=first, all_last_dates=wide["last_date_counts"],
                last_unadjusted_common=whole["last_common_date"],missing_closes=8152,
                later_sessions=0,complete_event_windows=0)


if __name__=="__main__":
    print(json.dumps(check(),indent=2))
