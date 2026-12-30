"""Synthetic already-classified overlap records only, no study inputs."""
from pathlib import Path
from runpy import run_path


api = run_path(str(Path(__file__).with_name("calendar_check.py")))
start, hour = api["start"], api["hour"]


def fixture():
    rows = []
    for index in range(488):
        stamp = (start + index * 6 * hour).strftime("%Y-%m-%dT%H:%MZ")
        rows.append(dict(decision=stamp, symbol="", status="blank"))
    return rows


def fund(row):
    row.update(symbol="AAA", status="bought")
    stamp = api["utc"](row["decision"])
    return dict(decision=row["decision"], symbol="AAA", entry=(stamp + hour).isoformat(),
                exit=(stamp + 25 * hour).isoformat(), reason="time", buy="1", sell="1", units="0.5",
                debit="0.5005", credit="0.4995", net="-0.001", gross="0", cap="0.62")


if __name__ == "__main__":
    full = [{}] * (1948 - 488) + fixture()
    suffix, reset = full[-488:], fixture()
    original_lots = [fund(suffix[1]), fund(suffix[90]), fund(suffix[112])]
    restart_lots = [fund(reset[2]), fund(reset[90])]
    suffix[2].update(symbol="AAA", status="busy")
    reset[111].update(symbol="AAA", status="close")
    both, diff = api["overlap"]("synthetic", "0", full, reset, original_lots, restart_lots)
    early, late = both
    assert early["reviews"] == 112 and late["reviews"] == 376
    assert early["identical_lots"] == 1 and early["exclusive_same_pick_busy"] == 1
    assert early["exclusive_changed_pick"] == 1 and early["restart_pick_only"] == 1
    assert early["last_pick_difference"] == "2026-08-28T18:00Z"
    assert late["last_purchase_difference"] == "2026-08-29T00:00Z"
    assert late["full_buy_only"] == late["exclusive_changed_pick"] == 1
    assert len(diff) == 4
    for invalid in ([restart_lots[0]], [restart_lots[0], dict(restart_lots[1], debit="0.6005")]):
        try:
            api["overlap"]("synthetic", "0", full, reset, original_lots, invalid)
        except ValueError:
            continue
        raise AssertionError("missing or mismatched lot passed")
    print("7 synthetic overlap checks and 2 invalid lot tests passed")
