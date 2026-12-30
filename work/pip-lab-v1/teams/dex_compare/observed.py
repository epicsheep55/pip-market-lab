"""Reproduce the one completed observation's descriptive tables locally."""
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "independent"))
import verify

FREEZE = "ffd3713816071451711904aef6a742ce2f7b6d0b24ca5ec64856abb826a3098a"
OBS = "3c7eb1698c5c7ffa1ce4e5dea164ec44563b58b211d46c9898a69435bf3aa8c0"
CHECK = "4a3b87cc264203b51b48a3e458c165765e6255b5fcc1647f67ec438f91d259d5"


def need(ok):
    if not ok:
        raise ValueError("Local result mismatch")


def summarize():
    result = verify.inspect(FREEZE, OBS)
    need(result == verify.canonical(HERE / "independent" / "Verified.json", CHECK))
    observation = verify.canonical(HERE / "Observation.json", OBS)
    original = verify.reference()
    rows = observation["comparison"]["leads"]
    n = len(rows)
    need(n == result["target_count"] == result["rows"] == 20)
    need(all(r["status"] == "exact" for r in rows))
    pairs = list(zip(original["shortlist"], rows, strict=True))
    directions = {}
    for key in ("m5", "h24"):
        tally = Counter(row[key] or "unknown" for row in rows)
        directions[key] = {k: tally[k] for k in ("both", "buy_only", "sell_only", "none", "unknown")}
        need(sum(directions[key].values()) == n and tally["both"] == result["counts"]["both_" + key])
    groups = {q: sum(ref["quote"] == q for ref, _ in pairs) for q in ("USDC", "WSOL")}
    need(sum(groups.values()) == n)
    ranges = {}
    for name in ("liquidity_ppm", "volume_ppm"):
        values = [r[name] for r in rows]
        need(all(type(x) is int for x in values))
        ranges[name] = [min(values), max(values)]
    time = observation["transport"]
    iso = lambda ms: datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat(timespec="milliseconds")
    sales_only = [r["rank"] for r in rows if r["m5"] == "sell_only"]
    return dict(experiment="PIP-244", source_sha256=verify.PIN, observation_sha256=OBS,
                reviewed_sha256=CHECK, readout_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                prior_completed_utc=iso(original["complete_ms"]), sent_utc=iso(time["sent_ms"]),
                received_utc=iso(time["received_ms"]), completed_utc=iso(time["complete_ms"]),
                prior_gap_ms=time["sent_ms"] - original["complete_ms"],
                transfer_elapsed_ms=time["elapsed_ms"], transfer_wall_ms=time["received_ms"] - time["sent_ms"],
                screening_inclusive_wall_ms=time["complete_ms"] - time["sent_ms"],
                age_header_seconds=time["age_seconds"], http_age_ms=result["transport_age_ms"],
                market_times_verified=result["verified_market_times"], request_count=result["attempts"],
                exact=result["counts"]["exact"], supported=result["counts"]["supported"],
                shared_labels=sum(ref["ambiguous_symbol"] for ref, _ in pairs), quote_counts=groups,
                transaction_directions=directions, sell_only_m5_ranks=sales_only, ranges=ranges,
                approved=observation["approved"], eligible_to_trade=observation["eligible_to_trade"])


def main():
    need(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
         and sys.dont_write_bytecode and __debug__ and sys.argv[1:] in (["save"], ["check"]))
    output = HERE / "Observed.json"
    need(output.resolve() == output)
    data = (json.dumps(summarize(), sort_keys=True, indent=2) + "\n").encode("ascii")
    if sys.argv[1] == "save":
        with output.open("xb") as f:
            f.write(data)
    need(output.read_bytes() == data)
    print("reconciled", sha256(data).hexdigest())


if __name__ == "__main__":
    main()
