"""Link selected paper trades to independently rebuilt five-minute timing intervals."""
import csv
import gzip
import hashlib
import io
import json
import struct
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
PINS = {
    "SelectedPlan.md": "b13c12d75b6b743ee0aa3a4a896c5df737953f63cd8a9f2894e216ce485a8f2f",
    "Evidence.json": "0674be61607e9bc85edcdc952924ede0fd3306c35c20459a1fa97542245a3d18",
    "Decisions.csv": "daaea95c9a46fa52b0008133e4a52e12f765dc8afdab06737d071778d1904ba5",
    "quality.csv.gz": "a1d56f818f3148bde16e8a786b7f320c8638bf98e198c845c61c698df7c489a5",
    "solana.bin": "f9250fff7464c3782bda5779837faffec95f7ffd750133ef550cff1461a4c6cd",
    "solana.json": "e5ee0a9524cb263600c9584324fe5a3b4f84133a5fd9482ec6382f24e40638ef",
}


def digest(b):
    return hashlib.sha256(b).hexdigest()


def require(x):
    if not x:
        raise ValueError("Selected source mismatch")


def read(path):
    data = path.read_bytes()
    require(digest(data) == PINS[path.name])
    return data


def epoch(text):
    return int(datetime.fromisoformat(text).timestamp())


def run():
    require(sys.version_info[:2] == (3, 12) and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode)
    read(HERE / "SelectedPlan.md")
    evidence = json.loads(read(HERE / "Evidence.json"))["groups"]["solana"]
    meta = json.loads(read(LAB / "inputs/solana.json"))
    hourly = read(LAB / "inputs/solana.bin")
    delayed = {(s, epoch(t)): lag for s, t, lag in evidence["delayed_first_slot"]}
    bounds = {"validation": ("2025-12-01", "2026-06-01"), "later": ("2026-06-01", "2026-12-01")}
    start = epoch("2025-12-01T00:00:00Z")
    end = epoch("2026-12-01T00:00:00Z")
    quality = {}
    quality_raw = gzip.decompress(read(LAB / "teams/tape/output/quality.csv.gz"))
    for q in csv.DictReader(io.StringIO(quality_raw.decode("ascii"))):
        t = int(q["t"])
        if not start <= t < end:
            continue
        s = q["symbol"]
        mask = int(q["active_mask"])
        require(int(q["active_slots"]) == mask.bit_count() and 0 <= mask < 4096)
        first = ((mask & -mask).bit_length() - 1) * 5 if mask else None
        require(q["first_active"] == (str(first) if mask else ""))
        offset = meta["symbols"].index(s) * meta["hours"] + (t - meta["start"]) // 3600
        price = struct.unpack_from("<d", hourly, offset * 56)[0]
        require((price > 0) == bool(mask))
        if (t // 3600) % 24 in (1, 22, 23):
            require(delayed.get((s, t)) == (first or None))
        require((s, t) not in quality)
        quality[s, t] = (price, first, mask.bit_count())
    require(len(quality) == 7 * 365 * 24)
    actual = {}
    status = {}
    seen = set()
    data = read(HERE.parent / "Decisions.csv")
    for x in csv.DictReader(io.StringIO(data.decode("ascii"))):
        if x["group"] != "solana":
            continue
        phase, cost, policy, day, asset = [x[k] for k in ("phase", "cost", "policy", "day", "symbol")]
        require(bounds[phase][0] <= day < bounds[phase][1])
        key = "/".join((phase, policy, cost))
        require((key, day) not in seen)
        seen.add((key, day))
        count = status.setdefault(key, Counter())
        count["scheduled"] += 1
        events = actual.setdefault(key, [])
        reason = x["reason"]
        if reason not in ("closed", "no_entry", "unpriced"):
            require(not x["entry"] and not x["exit"] and not x["gap"])
            continue
        t = epoch(day + "T00:00:00Z")
        observed = {h: quality[asset, t + h * 3600] for h in range(1, 23)}
        gap = next((h for h, item in observed.items() if item[0] == 0), None)
        require(reason == ("no_entry" if gap == 1 else "unpriced" if gap else "closed"))
        r = {"day": day, "symbol": asset, "reason": reason}
        events.append(r)
        count[reason] += 1
        if reason == "no_entry":
            require(not x["entry"] and not x["exit"])
            continue
        price_in, delay_in, slots_in = observed[1]
        require(x["entry"] == str(price_in))
        count["entered"] += 1
        count["entry_delayed"] += bool(delay_in)
        count["entry_sparse"] += slots_in < 12
        r.update(entry_first_slot_min=delay_in, entry_active_slots=slots_in)
        if reason == "unpriced":
            require(not x["exit"] and epoch(x["gap"]) == t + gap * 3600)
            r.update(first_missing_hour=gap)
            continue
        price_out, delay_out, slots_out = observed[22]
        require(x["exit"] == str(price_out))
        count["exit_delayed"] += bool(delay_out)
        count["exit_sparse"] += slots_out < 12
        count["closed_with_delay"] += bool(delay_in or delay_out)
        count["closed_with_sparse_endpoint"] += min(slots_in, slots_out) < 12
        minutes = 21 * 60 + delay_out - delay_in
        r.update(exit_first_slot_min=delay_out, exit_active_slots=slots_out,
                 duration_minute_bounds_exclusive=[minutes - 5, minutes + 5])
    require(len(status) == 32 and len(seen) == 365 * 16)
    cautious = {}
    for phase in bounds:
        prefix = phase + "/cautious/"
        same = actual[prefix + "standard"] == actual[prefix + "stress"]
        cautious[phase] = {"same_trades_at_both_costs": same, "standard": actual[prefix + "standard"]}
        if not same:
            cautious[phase]["stress"] = actual[prefix + "stress"]
    out = {"method": digest(Path(__file__).read_bytes()), "sources": PINS, "all_hours": len(quality),
           "decision_rows": len(seen), "solana": status, "cautious": cautious}
    encoded = (json.dumps(out, indent=2, sort_keys=True) + "\n").encode("ascii")
    result = HERE / "Timing.json"
    if not result.exists():
        with result.open("xb") as f:
            f.write(encoded)
    require(encoded == result.read_bytes())
    print("Timing SHA-256", digest(encoded))
    for k, v in status.items():
        if "/cautious/" in k:
            print(k, v)
    for phase, value in cautious.items():
        print(phase, "identical at both costs", value["same_trades_at_both_costs"])
        for entry in value["standard"]:
            if entry.get("entry_first_slot_min") or entry.get("exit_first_slot_min") or entry["reason"] != "closed":
                print(entry)


if __name__ == "__main__":
    run()
