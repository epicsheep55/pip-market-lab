"""Validate one sealed historical record, with no quote generation or application imports."""
from collections import Counter
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[3] / "live33/fixed/operator/sixty"
MANIFEST = "67e547640270d79faabeb7442ac6bb9de71b42b95731e7424a1c368bbd1b5849"
S = 1_000_000_000


def sealed():
    index = (ROOT / "ObservedHashes.json").read_bytes()
    assert sha256(index).hexdigest() == MANIFEST
    pins = json.loads(index)
    files = {}
    for name, digest in pins.items():
        raw = (ROOT / "one" / name).read_bytes()
        assert sha256(raw).hexdigest() == digest, name
        files[name] = json.loads(raw)
    r, d, o = (files[k + ".json"] for k in ("Research", "Detail", "Observations"))
    assert sha256((ROOT / "Plan.md").read_bytes()).hexdigest() == r["plan"]
    assert sha256((ROOT / "v4.py").read_bytes()).hexdigest() == r["code"]
    previous = pins["Research.json"]
    cuts = []
    for n in range(1, 13):
        name = f"Cut{n:02}.json"
        cut = files[name]
        assert cut["previous"] == previous and cut["position"] == n
        previous = pins[name]
        assert d["cuts"][n - 1] == dict(position=n, digest=previous)
        cuts.append(cut)
    previous = pins["Research.json"]
    requests = []
    for n in range(1, 4):
        name = f"Round{n}.json"
        batch = files[name]
        assert batch["previous"] == previous and batch["halt"] is None
        assert batch["cycles"] == o["cycles"][4*n-4:4*n]
        requests.extend(batch["requests"])
        previous = pins[name]
    assert previous == d["terminal"] and requests == d["requests"]
    return r, d, o, cuts


def checked():
    """Return the aggregate and the same validated snapshot, parsed once."""
    snapshot = sealed()
    r, d, o, cuts = snapshot
    profile, transport = r["profile"], r["transport"]
    assert profile["capital_exact"] == "8.00" and profile["cash"] == 7.4
    assert profile["funded"] and not transport["funded"] and not d["authorization"]
    for book in (profile, transport):
        assert book["reference_only"] and not any(book[k] for k in
            ("connected", "authorized", "armed", "positions", "pending"))
    assert not r["network_retries"] and r["scheduled"] == ["Order"] * 12
    assert d["halt"] is None and not d["guard"] and not d["problems"]
    start, end = o["start_us"], o["until_us"]
    assert r["sealed_us"] < start == r["start_us"] and end == r["until_us"] == start + 900_000_000
    reqs = d["requests"]
    assert all(i["status"] == 200 and i["send_wall_ns"] // 1000 == i["send_us"] for i in reqs)
    assert {k + "_200": n for k, n in d["counts"].items()} == d["statuses"]
    kinds = Counter(i["kind"] for i in reqs)
    assert kinds == dict(price=3, entry=3, sale=1)
    assert all(d["counts"][k] == v for k, v in kinds.items())
    gap = min(b[k] - a[k] for a, b in zip(reqs, reqs[1:]) for k in ("send_wall_ns", "send_ns"))
    assert gap >= 2_125_000_000
    coins, routed = set(), []
    reasons, evidence, stops, votes, sizes = (Counter() for _ in range(5))
    cycles, stages, windows, round_counts = [], [], [], [0, 0, 0]
    priced = recipients = expired = validated = 0
    previous = (start, 0)
    for pos, (c, cut, screen) in enumerate(zip(o["cycles"], cuts, d["screens"], strict=True), 1):
        assert pos == c["position"] == screen["position"] == cut["position"]
        assert all(c[k] == cut[k] for k in ("assigned_slots", "screen_us", "screen_ns",
                                            "enrolled_us", "enrolled_ns"))
        h = screen["health"]
        assert h["selected"] == h["quotes"] == len(c["rows"]) == 3
        priced += h["priced"]
        expired += h["expired"]
        publish = c["batch_publish"]
        for i, units in enumerate(("us", "ns")):
            div = (1000, 1)[i]  # compare at the least precise retained resolution
            assert (previous[i] <= c["screen_" + units] <= c["enrolled_" + units]
                    <= c["review_" + units] <= c["batch_review"][i] // div <= publish[i] // div)
            cycles.append(publish[i] - div * c["screen_" + units])
        assert publish[0] < end * 1000
        previous = (publish[0] // 1000, publish[1])
        assigned, marked = [], []
        for slot, (row, old) in enumerate(zip(c["rows"], cut["original"], strict=True), 1):
            idx = 3 * (pos - 1) + slot - 1
            diag, rec = d["diagnostics"][idx], d["details"][idx]
            assert (pos, slot) == (diag["position"], diag["slot"]) == (rec["position"], rec["slot"])
            assert row["slot"] == slot and row["selected"] and not row["started"]
            assert old["original"] == dict(row, attempt=None)
            assert all(diag[k] == v for k, v in old["inputs"].items())
            reason, flags = diag["reason"], diag["flags"]
            reasons[reason] += 1
            assert (reason == "repeat") == (row["coin"] in coins)
            if reason != "repeat":
                coins.add(row["coin"])
                sizes[(diag["target_8"], diag["target_10"])] += 1
            else:
                assert not flags and row["preflight"] is None
            evidence.update(k for k, v in flags.items() if v)
            if flags.get("rate"):
                marked.append(slot)
            assert row["amount"] == diag["target_8"] and diag["yes"] == sum(diag["votes"].values())
            votes[diag["yes"]] += 1
            assert not rec["fresh_all"] and rec["measures"] is None
            if reason != "assigned":
                assert not row["preflight"] and row["attempt"] is None and rec["dispatches"] == 0
                continue
            assigned.append(slot)
            round_counts[(pos - 1) // 4] += 1
            assert row["preflight"] and row["amount"] == 600000 and diag["bps"] == 74
            assert all(flags[k] for k in ("report", "safety", "macro", "migration", "mint",
                                          "rate", "recent_sale", "usd_mark", "tape_checked"))
            attempt = row["attempt"]
            stops[attempt["reason"]] += 1
            assert attempt["method"] == "order" and attempt["amount"] == 600000 and attempt["bps"] == 74
            legs = [i for i in reqs if (i["position"], i["slot"]) == (pos, slot)]
            routed.extend(legs)
            assert rec["dispatches"] == rec["prepared_starts"] == len(legs)
            stamps = rec["handshakes"]
            assert [i["kind"] for i in legs] == (["entry", "sale"] if len(legs) == 2 else ["entry"])
            for leg in legs:
                side = leg["kind"]
                assert leg["method"] == "order" and leg["bps"] == rec[side + "_bps"] == 74
                assert leg["amount"] == rec["amounts"][side][0]
                assert stamps[side] == [leg["send_wall_ns"], leg["send_ns"]]
            assert legs[0]["amount"] == 600000
            assert rec["amounts"]["entry"][2] == rec["entry_minimum"]
            for i, u in enumerate(("us", "ns")):
                div = (1000, 1)[i]
                assert (c["screen_"+u] <= rec["begin_"+u] <= c["enrolled_"+u]
                        <= stamps["entry"][i] // div <= stamps["entry_done"][i] // div
                        <= rec["finish_"+u] <= c["review_"+u])
                stages.append(publish[i] - div * rec["begin_"+u])
                windows.append(publish[i] - stamps["entry"][i])
                if len(legs) == 2:
                    assert (stamps["entry_done"][i] // div <= rec["entry_ok_"+u]
                            <= stamps["sale"][i] // div <= stamps["sale_done"][i] // div
                            <= rec["finish_"+u])
            if len(legs) == 2:
                validated += 1
                assert (pos, slot, attempt["event"], attempt["reason"]) == (1, 1, "sale_refused", "exit_response")
                assert legs[1]["amount"] == rec["entry_minimum"] == 614086023
                assert abs(Decimal(rec["impact"]["sale"])) > 1 and rec["amounts"]["sale"][2] == 569188
            else:
                assert attempt["event"] == "entry_refused" and rec["entry_ok_us"] is None
                assert "sale" not in rec["amounts"] and rec["sale_bps"] is None
                assert (pos, slot, attempt["reason"]) in {(4, 2, "entry_impact"), (8, 3, "entry_wrong_pool")}
                if attempt["reason"] == "entry_impact":
                    assert abs(Decimal(rec["impact"]["entry"])) > 1
        assert assigned == c["assigned_slots"]
        rates = [i for i in reqs if i["position"] == pos and i["kind"] == "price"]
        assert [i["recipient_slots"] for i in rates] == ([marked] if marked else [])
        recipients += len(marked)
    assert routed == [q for q in reqs if q["kind"] != "price"]
    assert len(d["details"]) == len(d["diagnostics"]) == 36
    assert max(cycles) < 30*S and max(stages) < 20*S and max(windows) <= 12*S
    events = [row["attempt"]["event"] for c in o["cycles"] for row in c["rows"] if row["attempt"]]
    assert events == ["sale_refused", "entry_refused", "entry_refused"]
    assert all(len(item["votes"]) == 12 and item["faults"] == 0 for item in d["diagnostics"])
    assert max(votes) == 2 and not d["authorization"] and not transport["positions"]
    assert len(cuts) == 12 and sum(round_counts) == len(events)
    origin = datetime(1970, 1, 1, tzinfo=UTC)
    result = dict(manifest_sha256=MANIFEST, cycles=len(cuts), selected=sum(reasons.values()),
                unique=len(coins), preconditions=dict(reasons), flags=dict(evidence),
                original_sizes={f"{a}/{b}": n for (a, b), n in sizes.items()},
                discovery_priced=priced, rate_recipients=recipients, requests=dict(kinds),
                assignments_by_round=round_counts, entry_validated=validated,
                stops=dict(stops), vote_totals={str(k): v for k, v in votes.items()},
                paired=events.count("pair"), approved=0, realized_exits=0, realized_proceeds=None,
                assigned_missing_pair=len(events) - events.count("pair"),
                assigned_no_reverse=len(events) - kinds["sale"], expired_attempts=events.count("expired"),
                chronology=dict(start_utc=(origin + timedelta(microseconds=start)).isoformat(),
                                elapsed_ns=publish[0] - start * 1000, min_send_gap_ns=gap,
                                max_cycle_to_publish_ns=max(cycles), max_stage_to_publish_ns=max(stages),
                                max_entry_send_to_publish_ns=max(windows), discovery_expired=expired))
    return result, snapshot


def check():
    return checked()[0]


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
