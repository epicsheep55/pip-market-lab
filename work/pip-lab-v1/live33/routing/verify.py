"""PIP-465. Re-run the local scheduling projections against synthetic inputs only."""
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path
import sys


HERE = Path(__file__).resolve().parent
APP = HERE.parents[3] / "outputs/crypto_consensus"
BASE = "161add69935ef315894c7eee1d4709323273adf6b0a555d5eeffd23eaa0d8d6f"
FILES = (
    "Baseline.json", "Review.md", "Handoffs.md", "Owners.json", "budget.py", "separation.py", "verify.py",
    "barriers/Timing.md", "barriers/slow_sibling.py", "barriers/skip_reasons.py", "barriers/demand.py",
    "barriers/probe_cycle.py", "critic/Original.json", "critic/Quota.md", "critic/Retry.md", "critic/retry.py",
    "critic/Coexist.md", "critic/coexist.py", "critic/isolation.py", "critic/Isolation.md",
)


def read(name):
    path = HERE / name
    assert path == path.resolve() and path.is_relative_to(HERE) and 0 < path.stat().st_size <= 120_000
    return path.read_bytes()


def check_links(name, raw):
    for link in re.findall(r"\]\(([^)]+)\)", raw.decode("utf-8")):
        path = ((HERE / name).parent / link).resolve()
        if path == HERE / "Result.json":
            continue
        assert path.is_relative_to(HERE) or (
            path.is_relative_to(APP) and path.suffix == ".py"
            and path.relative_to(APP).parts[0] in ("data", "core", "agents", "tests")
        ), link
        assert path.is_file(), link


def run(name):
    assert name in FILES and name.endswith(".py")
    return run_path(str(HERE / name))


def result():
    if sys.version_info[:2] != (3, 12) or not __debug__:
        raise RuntimeError("Run the projections with Python 3.12 and assertions enabled")
    evidence = {}
    for name in FILES:
        raw = read(name)
        evidence[name] = sha256(raw).hexdigest()
        if name.endswith(".md"):
            check_links(name, raw)
    assert evidence["Baseline.json"] == BASE
    owners = json.loads(read("Owners.json"))
    assert {r["id"] for r in owners} == {"routing", "critic", "barriers"}
    assert len(owners) == len({r["file"] for r in owners}) == 3
    assert all(r["file"] in FILES and r["task"] for r in owners)
    timings = run("budget.py")
    queue = timings["check"]()
    sale = run("barriers/slow_sibling.py")["check"]()
    reasons = run("barriers/skip_reasons.py")["check"]()
    probe = run("barriers/probe_cycle.py")["check"]()
    demand_module = run("barriers/demand.py")
    demand = demand_module["check"]()
    refusal = run("critic/retry.py")["check"]()
    coexist = run("critic/coexist.py")["check"]()
    display = run("separation.py")
    projection = display["check"](demand_module)
    challenged = run("critic/isolation.py")["check"](display["project"])
    assert len(sale["cases"]) == 6 and reasons["cases"] == 19 and demand["cases"] == 43
    assert probe["cases"] == 16 and probe["cycles_per_case"] == 15
    assert probe["issued_calls"] == probe["votes"] == demand["network_calls"] == 0
    assert refusal["extra_retries"] == refusal["changed_refusals"] == 0
    assert queue["unchanged_dispatch_scenarios"] == 432 and queue["source_projection_sha256"] == BASE
    # Cross-check the critic's independent arrival-time calculation using
    # the lock model. The six sends must be unchanged until the pacing delay.
    delays = [(3000, 3000)] * 3
    ordinary = timings["replay"](delays)
    delayed = timings["replay"](delays, 2100 - 50)
    assert ordinary[-1]["end_ms"] == coexist["queue_without_probe_ms"] == 18000
    assert delayed[-1]["stage"] == "exit in progress"
    assert delayed[-1]["end_ms"] == coexist["deadline_ms"] == 20000
    assert delayed[-1]["starts_ms"][-1] + 3000 == coexist["queue_with_probe_ms"] == 20050
    assert challenged["cases"] == 148 and projection["fictional_combinations"] == 864
    assert challenged["mutated_inputs"] == challenged["unexpected_labels"] == challenged["scanner_fields_returned"] == 0
    assert projection["new_provider_requests"] == projection["changed_reviews"] == projection["active_quote_credit"] == 0
    return {
        "id": "PIP-465", "decision": "Keep the existing schedule. No extra diagnostic request.",
        "synthetic_only": True, "fresh_sales": 0, "network_requests": 0, "trade_authority": False,
        "queue": queue, "sale_age": sale, "first_refusals": reasons, "probe_cycles": probe,
        "no_demand": demand, "cooldown": refusal, "reference_contention": coexist,
        "historical_display": projection, "display_challenge": challenged, "sha256": evidence,
    }


if __name__ == "__main__":
    expected = (json.dumps(result(), sort_keys=True, indent=2) + "\n").encode()
    assert read("Result.json") == expected
    print("PIP-465 verified. Synthetic routing, cooldown and reference isolation controls passed. No provider requests.")
