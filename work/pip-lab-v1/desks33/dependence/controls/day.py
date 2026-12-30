"""Independent count identities for archived public aggregates, without recreating ballots."""
from datetime import UTC, datetime
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
PINS = {
    "day/Summary-14.json": "ff696f90c5edb0a4993f22f66f3197c290d9887c3a29cb0f5ffb89ca088d8b15",
    "day/README.md": "fb1e5acb737fa78ac171300e9773324c269ec210ac1da8b0843e6d59ce81c763",
    "visits/README.md": "c2bd71b0eacfd42e21ce728c421774c0149e476204aa1fbe3ec998a67e561222",
}
REQUIRED = {"RUG_GUARD", "MACRO_CHIEF", "LIQUIDITY_WARDEN", "MIGRATION",
            "POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER"}
HISTORY = {"DEV_WATCHER", "TG_SCANNER", "X_SENTIMENT"}
ROLES = REQUIRED | HISTORY | {"WHALE_TRACKER", "VOLUME_ANALYST"}


def _utc(t):
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _table(n, x, y, both):
    return dict(yes_yes=both, yes_no=x-both, no_yes=y-both, no_no=n-x-y+both)


def _total(records):
    out = {}
    for k, value in records[0].items():
        if k in ("index", "start_utc", "end_exclusive_utc", "gap_seconds", "regular"):
            continue
        if type(value) is list:
            out[k] = [sum(v) for v in zip(*(r[k] for r in records), strict=True)]
        elif type(value) is dict:
            out[k] = {role: sum(r[k][role] for r in records) for role in value}
        else:
            out[k] = sum(r[k] for r in records)
    return out


def proof():
    checks = 0
    def require(ok):
        nonlocal checks
        if not ok:
            raise ValueError("archived role totals or membership disagree")
        checks += 1

    def read(path, pin):
        data = (ROOT / path).read_bytes()
        require(sha256(data).hexdigest() == pin)
        return data

    def inspect(block):
        n, histogram, no = block["rows"], block["histogram"], block["negative"]
        wait = block["waiting"]
        require(len(histogram) == 13 and set(no) == ROLES and set(wait) == HISTORY)
        require(all(type(x) is int and 0 <= x <= n for x in (*histogram, *no.values(), *wait.values())))
        require(sum(histogram) == n == block["history_consistent"])
        require(sum(k*v for k, v in enumerate(histogram)) == 12*n - sum(no.values()))
        require(max((k for k, v in enumerate(histogram) if v), default=None) == block["best"])
        require(0 <= block["stored_approvals"] == block["actual_pattern"] <= sum(histogram[10:]))
        require(all(wait[k] <= no[k] for k in wait))
        require(max(0, sum(wait.values())-2*n) <= block["waiting_all"] <= min(wait.values()))
        smart = _table(n, n-no["WHALE_TRACKER"], n-no["VOLUME_ANALYST"], block["smart_and_volume"])
        risk = _table(n, n-no["RUG_GUARD"], n-no["MACRO_CHIEF"], block["both_veto_yes"])
        require(min(smart.values()) >= 0 and min(risk.values()) >= 0)
        return smart, risk

    raw = {k: read(k, pin) for k, pin in PINS.items()}
    summary = json.loads(raw["day/Summary-14.json"])
    overall = summary["complete"]
    require(len(summary["ids"]) == len(overall["windows"]) == 14 and overall["missing"] == [])
    original = [w for section in ("initial", "underway", "prior_followup", "additional")
                for w in summary[section]["windows"]]
    require(original == overall["windows"])
    previous = int(datetime(2026, 12, 27, 23, 10, tzinfo=UTC).timestamp())
    windows = []
    for i, w in enumerate(overall["windows"]):
        path = f"visits/window-{i}.json" if i < 5 else f"day/reviews-{i:02}.json"
        # Earlier ids also cite a distinct report. Only the visits digest is in scope.
        data = json.loads(read(path, summary["ids"][i].split("/")[0]))
        v = data["summary" if i < 5 else "visits"]
        require(w["index"] == i and v["start"] == previous)
        require(v["end"]-v["start"] == w["seconds"] == (1200 if not i else 5400 if i < 5 or i == 13 else 7200))
        previous = v["end"]
        a, seven, required = (v[k] for k in ("all", "seven", "mandatory_except_holder"))
        smart, risk = inspect(a)
        tables = [(smart, risk), inspect(seven), inspect(required)]
        for j, (larger, subset) in enumerate(((a, seven), (seven, required))):
            require(all(0 <= x-y <= larger["rows"]-subset["rows"]
                        for k in ("negative", "waiting") for x, y in
                        ((larger[k][role], subset[k][role]) for role in larger[k])))
            require(all(x >= y for x, y in zip(larger["histogram"], subset["histogram"], strict=True)))
            require(0 <= larger["waiting_all"]-subset["waiting_all"] <= larger["rows"]-subset["rows"])
            require(all(t[k] >= u[k] for t, u in zip(tables[j], tables[j+1], strict=True) for k in t))
        require(seven["histogram"] == [0]*7 + a["histogram"][7:])
        require(all(required["negative"][k] == 0 for k in REQUIRED))
        require(required["rows"] == a["both_veto_yes"] == a["rows"]-a["negative"]["MACRO_CHIEF"])
        eight = required["rows"] - required["negative"]["DEV_WATCHER"]
        require(0 <= a["actual_pattern"] == seven["actual_pattern"] == required["actual_pattern"] <= eight)
        n, t = a["rows"], w["totals"]
        require(n == t["rows"] == 3*a["cycles"] and a["pools"] == t["first_pool"] == n-t["repeats"])
        require(w["negative"] == a["negative"] and w["histogram"] == a["histogram"])
        require(w["gap"] == v["largest_absence_seconds"] and sum(w["causes"].values()) == n)
        require(type(w["regular"]) is bool and (n > 0 or not w["regular"]))
        require(t["gate_no"] == a["negative"]["MACRO_CHIEF"] and t["gate_yes"] == t["both"] == a["both_veto_yes"])
        require(t["approved"] == a["stored_approvals"] and t["required"] == a["actual_pattern"])
        require(t["ten"] == sum(a["histogram"][10:]) and t["histories"] == n)
        if i >= 5:
            require(data["period"] == i and data["pin"] == summary["pin"])
            for label, group in (("all", a), ("seven", seven), ("mandatory_except_holder", required)):
                x = data["counts"][label]["totals"]
                require(all(x.get(k, 0) == group[k] for k in ("rows", "cycles", "pools", "stored_approvals")))
                require(x.get("holder_no", 0) == group["negative"]["DEV_WATCHER"])
            require(data["counts"]["all"]["quote_state"].get("verified_full", 0) == t["verified"])
        windows.append(dict(index=i, start_utc=_utc(v["start"]), end_exclusive_utc=_utc(v["end"]),
                            seconds=w["seconds"], gap_seconds=w["gap"], regular=w["regular"], rows=n, cycles=a["cycles"],
                            first_pool=a["pools"], repeats=t["repeats"], excluded=sum(v["excluded"].values()),
                            histogram=a["histogram"], negative=a["negative"], waiting=a["waiting"],
                            waiting_all=a["waiting_all"], smart_volume=smart, rug_macro=risk,
                            both=t["both"], seven_plus=seven["rows"], ten_plus=t["ten"], mandatory=eight,
                            actual_pattern=t["required"], approved=t["approved"], full_quotes=t["verified"]))
    total = _total(windows)
    empty = [w["index"] for w in windows if not w["rows"]]
    require(previous == summary["through"] == int(datetime(2026, 12, 28, 23, tzinfo=UTC).timestamp()))
    require(total["seconds"] == overall["observed_seconds"] and len(empty) == overall["empty"])
    require(sum(w["regular"] for w in windows) == overall["regular"])
    require(max(w["gap_seconds"] for w in windows) == overall["longest_bound"])
    require(overall["negative"] == total["negative"])
    for key, value in overall["totals"].items():
        require(sum(w["totals"][key] for w in original) == value)
    visits = _total(windows[1:5])
    require((visits["rows"], visits["cycles"], visits["first_pool"], visits["repeats"]) == (2148, 716, 196, 1952))
    require((visits["mandatory"], visits["smart_volume"]["yes_yes"], visits["waiting_all"]) == (21, 24, 354))
    return dict(checks=checks, windows=windows, overall=total, empty=empty,
                span=dict(start_utc=windows[0]["start_utc"], end_exclusive_utc=windows[-1]["end_exclusive_utc"],
                          regular=overall["regular"], longest_bound_seconds=overall["longest_bound"]),
                overlap=dict(initial_rows=windows[0]["rows"], visits_rows=visits["rows"],
                             visits_start_utc=windows[1]["start_utc"], visits_end_exclusive_utc=windows[4]["end_exclusive_utc"],
                             first_five_rows=total["rows"]-_total(windows[5:])["rows"]),
                limits="The first five visits periods already belong to the day. Pool counts reset per "
                       "window. Smart Money is WHALE_TRACKER, Volume is VOLUME_ANALYST and the holder "
                       "role is DEV_WATCHER. Empty windows contribute no votes. No event identities, "
                       "timed sales or independent ballot trials are reconstructed.")
