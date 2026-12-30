"""Offline reconciliation of the separately recorded, one-time PIP-237 observation."""
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import re
import sys

ROOT = Path(__file__).resolve().parent
PINS = {
    "Freeze.json": "07cbaad3ff10144aa670543e7852cab3f6030340504471e83c0827ac5b28e83b",
    "Release.json": "f5f9dae77418d65497b7554595e3c822f1a4bad0c8230710d1d38ac900aeb75f",
    "Snapshot.json": "53146f1618c2177ef6ce4d72057c9f3a5d7c9f3b9991dc6aa6bf6c8962c2bc49",
    "independent/Verified.json": "59941413070e28450596ca0788aed687c8f6117d02c7cd6354d4df7172f631a8",
}


def require(ok):
    if not ok:
        raise ValueError("Local observation check failed")


def read(name):
    path = ROOT / name
    require(path.resolve() == path and path.is_relative_to(ROOT) and path.is_file())
    return path.read_bytes()


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def time_text(ms):
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat(timespec="milliseconds")


def audit():
    data = {k: read(k) for k in PINS}
    require({k: digest(v) for k, v in data.items()} == PINS)
    obs = json.loads(data["Snapshot.json"])
    rev = json.loads(data["independent/Verified.json"])
    frozen = json.loads(data["Freeze.json"])
    release = json.loads(data["Release.json"])
    claim = json.loads(read("Claim.json"))
    require(digest(read("Claim.json")) == obs["claim_sha256"])
    require(obs["source_sha256"] == claim["pin"] == rev["source"] == release["source_sha256"] == PINS["Freeze.json"])
    require(rev["summary_sha256"] == PINS["Snapshot.json"] and rev["result"] == "verified_summary_only")
    require(frozen["freeze_ms"] <= claim["claimed_ms"] <= obs["complete_ms"] - obs["total_ms"])
    require(not obs["approved"] and not obs["eligible_to_trade"] and not rev["order_authority"])
    require(obs["attempts"] == len(obs["pages"]) == 2 and obs["more_available"])
    p, q = obs["pages"]
    text = read("Observed.md").decode("utf-8")
    require(all(time_text(page[k])[11:23] in text for page in (p, q) for k in ("sent_ms", "received_ms")))
    require(all(page["rows"] == 1000 and f'{page["bytes"]:,}' in text and
                page["received_ms"] - page["sent_ms"] == page["transport_ms"] for page in (p, q)))
    gap = q["sent_ms"] - p["received_ms"]
    require(gap == 3043 and obs["total_ms"] == rev["total_ms"] == 5216)
    require(obs["complete_ms"] - min(p["effective_ms"], q["effective_ms"])
            == obs["oldest_transport_ms"] == rev["oldest_transport_ms"] == 5551)
    require(obs["rows"] == rev["rows"] == 2000 and obs["duplicate_pool_ids"] == 0)
    require(obs["excluded"] == dict(quote_pair=309, symbol=105, spoof=6, program=2, low_volume=1096))
    require(sum(obs["excluded"].values()) == rev["excluded"] == 1518)
    require(sum(obs["supported_layouts"].values()) == 1578 == obs["eligible_pools"] + 1096)
    require(obs["eligible_pools"] == rev["pools"] == 482 == obs["unique_bases"] + 53)
    require(obs["unique_bases"] == rev["distinct_base_mints"] == obs["reported_time_unknown"] == 429)
    require(obs["quotes"] == dict(WSOL=224, USDC=191, USDT=14) and obs["mints_with_shared_symbol"] == 46)
    require(len(obs["shortlist"]) == rev["missing_shortlist_time"] == rev["shortlisted"] == 20)
    labels = sum(r["ambiguous_symbol"] for r in obs["shortlist"])
    require(labels == 13 and Counter(r["quote"] for r in obs["shortlist"]) == dict(USDC=17, WSOL=3))
    files = dict(PINS)
    for name in ["observed.py", "Observed.md", *re.findall(r"\]\((?!https://)([^)]+)\)", text)]:
        files[name] = digest(read(name))
    require(files["README.md"] == release["guide_sha256"])
    require(all(files[k] == v for k, v in PINS.items()))
    return dict(files=files, start_utc=time_text(obs["complete_ms"] - obs["total_ms"]),
                finish_utc=time_text(obs["complete_ms"]), total_ms=obs["total_ms"], gap_ms=gap,
                rows=obs["rows"], eligible=obs["eligible_pools"], unique_mints=obs["unique_bases"],
                missing_times=obs["reported_time_unknown"], shortlist_shared_symbols=labels,
                scope="Retained summary only. No additional market requests or order authority.")


if __name__ == "__main__":
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
            and sys.version_info[:2] == (3, 12))
    writing = sys.argv[1:] == ["seal"]
    require(writing or (len(sys.argv) == 3 and sys.argv[1] == "check"))
    output = (json.dumps(audit(), sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
    path = ROOT / "Observed.json"
    require(path.resolve() == path)
    if writing:
        with path.open("xb") as handle:
            handle.write(output)
    else:
        require(digest(output) == sys.argv[2])
    require(read(path.name) == output)
    print("observed", digest(output))
