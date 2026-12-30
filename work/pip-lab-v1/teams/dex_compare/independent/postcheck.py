"""Independent post-observation audit for PIP-244. Uses saved files only."""
from collections import Counter
from datetime import datetime, UTC
from hashlib import sha256
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCE = ROOT.parent / "solana_catalog" / "Snapshot.json"
PINS = {
    "source": "53146f1618c2177ef6ce4d72057c9f3a5d7c9f3b9991dc6aa6bf6c8962c2bc49",
    "freeze": "ffd3713816071451711904aef6a742ce2f7b6d0b24ca5ec64856abb826a3098a",
    "observation": "3c7eb1698c5c7ffa1ce4e5dea164ec44563b58b211d46c9898a69435bf3aa8c0",
    "verified": "4a3b87cc264203b51b48a3e458c165765e6255b5fcc1647f67ec438f91d259d5",
}


def need(ok):
    if not ok:
        raise ValueError("local mismatch")


def hashed(path, pin):
    need(path.resolve() == path and (path == SOURCE or path.is_relative_to(ROOT)))
    data = path.read_bytes()
    need(sha256(data).hexdigest() == pin)
    return data


def encode(obj):
    return (json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":")) + "\n").encode("ascii")


def read(path, pin):
    data = hashed(path, pin)
    obj = json.loads(data)
    need(encode(obj) == data)  # also rejects duplicate keys or noncanonical fields
    return obj


def utc(ms):
    s, fraction = divmod(ms, 1000)
    return datetime.fromtimestamp(s, UTC).strftime("%Y-%m-%dT%H:%M:%S.") + f"{fraction:03d}Z"


def sides(records, field):
    c = Counter(x[field] for x in records)
    need(set(c) <= {None, "both", "none", "buy_only", "sell_only"})
    return dict(missing=c[None], zero_both=c["none"], buy_only=c["buy_only"], sell_only=c["sell_only"],
                both=c["both"], any_positive=c["buy_only"]+c["sell_only"]+c["both"],
                positive_ranks=[x["rank"] for x in records if x[field] in ("both", "buy_only", "sell_only")])


def ratio(records, field):
    values = [x[field] for x in records if x[field] is not None]
    need(all(type(i) is int and i >= 0 for i in values))
    return dict(min_ppm=min(values), max_ppm=max(values), missing=len(records)-len(values),
                below_million=sum(i < 1_000_000 for i in values), at_million=values.count(1_000_000),
                above_million=sum(i > 1_000_000 for i in values))


def main():
    source = read(SOURCE, PINS["source"])
    lock = read(ROOT / "Freeze.json", PINS["freeze"])
    obs = read(ROOT / "Observation.json", PINS["observation"])
    check = read(HERE / "Verified.json", PINS["verified"])
    claim = read(ROOT / "Claim.json", obs["claim_sha256"])
    need(lock["source_sha256"] == obs["source_sha256"] == check["source_sha256"] == PINS["source"])
    need(lock["experiment"] == obs["experiment"] == check["experiment"] == "PIP-244")
    need(claim["pin"] == obs["freeze_sha256"] == check["freeze_sha256"] == PINS["freeze"])
    need(check["claim_sha256"] == obs["claim_sha256"] and check["observation_sha256"] == PINS["observation"])
    need(check["reviewer_sha256"] == lock["inputs"]["independent/verify.py"])
    need(check["result"] == "verified_retained_comparison" and len(lock["inputs"]) == 13)
    for name, pin in lock["inputs"].items():
        hashed(ROOT / name, pin)
    need(obs["status"] == "measured" and obs["reason"] is None and obs["attempts"] == check["attempts"] == 1)
    need(obs["research_only"] is True and obs["eligible_to_trade"] is check["eligible_to_trade"] is False)
    need(obs["approved"] == check["approved"] == 0 and obs["row_time_verified"] is False)
    t = obs["transport"]
    sent, received, end = (t[k] for k in ("sent_ms","received_ms","complete_ms"))
    need(source["complete_ms"] <= lock["freeze_ms"] <= claim["claimed_ms"] <= sent <= received <= end)
    need(not 9 <= sent // 60000 % 60 <= 22)
    need(received-sent <= 20000 and end-sent <= 25000 and abs(t["elapsed_ms"]-(received-sent)) <= 1000)
    need(t["age_seconds"] is None and t["date_ms"] <= sent and t["date_ms"] % 1000 == 0)
    need(t["effective_ms"] == t["date_ms"] and end-t["effective_ms"] == check["transport_age_ms"] <= 120000)
    gap = sent - source["complete_ms"]
    need(gap == check["source_completion_to_request_ms"])
    timing = dict(previous_completion=utc(source["complete_ms"]), sent=utc(sent), received=utc(received),
                  complete=utc(end), gap_ms=gap, wall_ms=received-sent, elapsed_ms=t["elapsed_ms"],
                  through_screening_ms=end-sent, http_age_at_completion_ms=end-t["date_ms"],
                  age_header_seconds=t["age_seconds"], response_bytes=t["bytes"])
    sample = source["shortlist"]
    records = obs["comparison"]["leads"]
    need(20 == check["target_count"] == check["rows"] == obs["comparison"]["rows"] == len(sample) == len(records))
    need(len({x[k] for x in sample for k in ("pool", "mint")}) == 40)
    need(all(x["observation_ms"] is None for x in sample) and check["verified_market_times"] == 0)
    for i, x in enumerate(records, 1):
        need(x["rank"] == i and x["status"] == "exact" and x["other_pool"] is False)
        need(all(type(x[k]) is int and x[k] == 1 for k in ("pool_hits","chain_hits","base_hits","quote_hits")))
    day, short = (sides(records,k) for k in ("h24","m5"))
    liq, volume = (ratio(records,k) for k in ("liquidity_ppm","volume_ppm"))
    support = {x["rank"] for x in records if (x["liquidity_ppm"] or 0) >= 500000 and
               (x["volume_ppm"] or 0) >= 1 and x["h24"] == "both"}
    expected = dict(exact=len(records), duplicate_pool=0, wrong_chain=0, wrong_quote=0, wrong_base=0,
                    missing_pool=0, other_pool=0, both_h24=day["both"], both_m5=short["both"],
                    label_agrees=sum(x["raydium"] is True for x in records), liquidity_known=20-liq["missing"],
                    volume_known=20-volume["missing"], liquidity_half=sum((x["liquidity_ppm"] or 0)>=500000 for x in records),
                    volume_positive_ppm=sum((x["volume_ppm"] or 0)>0 for x in records), supported=len(support),
                    support_unknown=sum(any(x[k] is None for k in ("liquidity_ppm","volume_ppm","h24")) for x in records))
    need(encode(expected) == encode(obs["comparison"]["counts"]) == encode(check["counts"]))
    return dict(experiment="PIP-244", pins=PINS, code_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                frozen_files=len(lock["inputs"]), timing_utc=timing, denominator=len(records), counts=expected,
                quote_groups=dict(Counter(x["quote"] for x in sample)),
                ambiguous_symbols=sum(x["ambiguous_symbol"] for x in sample),
                h24=day, m5=short, liquidity=liq, volume=volume, verified_market_times=0,
                limit="Retained fields only. No independent recovery of the body, market times, depth, execution or gains.")


if __name__ == "__main__":
    need(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    need(sys.argv[1:] in (["save"], ["check"]))
    data = encode(main())
    target = HERE / "Observed.json"
    need(target.resolve() == target)
    if sys.argv[1:] == ["save"]:
        with target.open("xb") as f:
            f.write(data)
    need(target.read_bytes() == data)
    print("verified", sha256(data).hexdigest())
