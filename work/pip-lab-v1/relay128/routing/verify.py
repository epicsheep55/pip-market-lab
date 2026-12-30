"""Read-only, Python 3.12, bounded replay of PIP-441 and its independent checks."""
from collections import Counter, defaultdict
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json
import re
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
STEPS = LAB / "progress50/steps"
PINS = {
    "amounts/Rows.json": "ec8aaa1600c010c3cf888a6855e4b3c50193b5e047fc221514ddf50736ad599d",
    "amounts/Agreement.json": "1d44a9d5d5f9094a4c09cd5f5a13ca840e0be4df685c40b70b4028ccca2954eb",
    "amounts/capture.py": "70b92ac85726f83d9cda423a48154a91165d354498a62dd3b12c9ef08f01446e",
    "grouping/read.py": "a3cd687f3d5d76b4fd3b95a5d80c68ba11d0ec88521c8ffd93e2c8d1693fcd8f",
    "revisit/collect.py": "ffc75c783aec63226906553af2db9ba8dbaadd6a38357e66cd217a7b74ecf829",
    "sample/first.py": "83678b83912e265007c3c1f578a0df2c2fe1aaacc689190435bee31bb532f1b0",
}


def bounded(file):
    if file.resolve() != file or not file.is_file() or not 0 < file.stat().st_size <= 200_000:
        raise ValueError(f"Unexpected proof path or size for {file.name}")
    return file.read_bytes()


def archive():
    # Pin the projection chain as static bytes only. Never import a collector.
    data = {name: bounded(STEPS / name) for name in PINS}
    for name, content in data.items():
        assert sha256(content).hexdigest() == PINS[name], name
    agreement = json.loads(data["amounts/Agreement.json"])
    assert agreement["agree"] is True and agreement["projection"] == PINS["amounts/Rows.json"]
    assert agreement["observer"] == PINS["amounts/capture.py"]
    assert b"len(set((x['cycle'],x['asset'])for x in rows))==len(rows)" in data["revisit/collect.py"]
    rows = json.loads(data["amounts/Rows.json"], parse_float=Decimal)
    assert len(rows) == 151 == agreement["study"]["all"]["rows"]
    assert all(r["i"] == i and 1798592400 <= r["at"] < 1798594200 for i, r in enumerate(rows))
    assert all(a["at"] <= b["at"] and a["cycle"] <= b["cycle"] for a, b in zip(rows, rows[1:]))
    assert len({(r["cycle"], r["asset"]) for r in rows}) == len(rows)
    assert all(type(r["source"]) is bool and type(r["principal"]) is int for r in rows)
    return rows, agreement["study"]["all"]


def job(r):
    # Keep review facts as metadata. The anonymous market and proposed size
    # describe the evaluation slot. They are not raw provider instructions.
    return {
        "review": str(r["i"]), "cycle": str(r["cycle"]),
        "market": json.dumps([r["asset"], r["pool"], r["base"]]),
        "size": f"{r['principal']} micro-USDC proposed",
        "requested_at": None, "source": None, "operation": None, "parameters": None,
        "freshness": None, "observed_at": None, "expires_at": None,
        "status": None, "result": None, "record": deepcopy(r),
    }


def distinct(rows, *fields):
    return len({tuple(r[f] for f in fields) for r in rows})


def replay(modules):
    rows, reference = archive()
    jobs = [job(r) for r in rows]
    control = list(range(len(rows)))
    producers = modules["routing"]["schedule"](jobs)
    assert jobs == [job(r) for r in rows]
    modules["fanout"]["audit"](jobs, producers)
    metrics = modules["bounds"]["compute"](jobs, producers)
    assert producers == control and [jobs[i]["record"] for i in producers] == rows
    assert metrics["complete_identity"] == metrics["candidate_pairs"] == metrics["avoided_jobs"] == 0
    market = ("asset", "pool", "base")
    counts = {
        "cycles": distinct(rows, "cycle"), "markets": distinct(rows, *market),
        "market_principal": distinct(rows, *market, "principal"),
        "cycle_market": distinct(rows, "cycle", *market),
        "cycle_market_principal": distinct(rows, "cycle", *market, "principal"),
        "at_cycle_market_principal": distinct(rows, "at", "cycle", *market, "principal"),
        "timestamps": distinct(rows, "at"),
    }
    assert counts == modules["critic"]["check"]()
    assert counts["markets"] == reference["markets"] and counts["market_principal"] == reference["market_sizes"]
    by_time = defaultdict(list)
    for r in rows:
        by_time[(r["cycle"], r["at"], r["principal"], r["base"])].append(r["i"])
    collisions = [indices for indices in by_time.values() if len(indices) > 1]
    assert collisions == [[77, 78], [93, 94]]
    assert all(len({jobs[i]["market"] for i in indices}) > 1 for indices in collisions)
    assert jobs[139]["market"] == jobs[143]["market"] and rows[139]["quote"] and rows[143]["exit_skipped"]
    assert rows[139]["cycle"] + 1 == rows[143]["cycle"]
    reasons = dict(Counter(r["quote_reason"] for r in rows))
    assert reasons == reference["reasons"]
    assert sum(r["veto"] for r in rows) == reference["veto"] == len(rows)
    return {
        "window_utc": "[2026-12-30T01:00:00Z,2026-12-30T01:30:00Z)",
        "control_evaluation_slots": len(control), "replay": metrics,
        "review_order_unchanged": True, "distinct_review_keys": counts,
        "unique_cycle_asset_required_by_archive": True,
        "same_cycle_time_base_size_different_markets": collisions,
        "cross_cycle_verified_then_skipped": [139, 143],
        "proposed_micro_usdc": dict(Counter(str(r["principal"]) for r in rows)),
        "quote_reason": reasons, "skipped_exit_flags": sum(r["exit_skipped"] for r in rows),
        "vetoes": sum(r["veto"] for r in rows),
        "missing_quote_amount_and_return": sum(r["amount"] is None and r["back"] is None for r in rows),
        "provider_calls": None, "provider_calls_avoided": None,
        "credits_saved": None, "time_saved": None, "fresh_paper_sales": 0,
    }


def tests(modules):
    sample = dict(
        cycle="17", market="A/B@pool1", requested_at="2026-12-30T01:00:10Z",
        observed_at="2026-12-30T01:00:00Z", expires_at="2026-12-30T01:01:00Z",
        freshness="60s", size="500000 USDC-6", source="feed-A", operation="read",
        parameters="v1", status="ok", result="result-A", review="r0",
    )
    schedule = modules["routing"]["schedule"]
    assert schedule([]) == []
    modules["identity"]["self_test"]()
    summaries = {
        "identity": "passed", "freshness": modules["freshness"]["self_test"](),
        "fanout": modules["fanout"]["self_test"](),
        "invalid_maps_rejected": modules["bounds"]["self_test"]()["rejected_maps"],
    }
    for name, expected in [("barriers", 12), ("failures", 89), ("mutation", 244), ("oracle", 4680)]:
        summaries[name] = modules[name]["check"](schedule, sample.copy())
        assert summaries[name] == expected
    # The failed first verifier applied the same veto to a different operation.
    # A different operation is a new identity. It cannot cancel two valid peers.
    for changes, expected, identical_pair in [
        ({"expires_at": sample["requested_at"]}, [0, 1, 2], [0, 1]),
        ({"observed_at": "2026-12-30T01:00:11Z"}, [0, 1, 2], [0, 1]),
        ({"observed_at": "2026-12-30T01:00:01Z"}, [0, 1, 2], [0, 0]),
        ({"expires_at": "2026-12-30T01:00:59Z"}, [0, 1, 2], [0, 0]),
        ({"expires_at": "2026-12-30T01:01:01Z"}, [0, 1, 2], [0, 1]),
        ({"expires_at": None}, [0, 1, 2], [0, 1]),
        ({"observed_at": None}, [0, 1, 2], [0, 1]),
        ({"extra_route": "unknown"}, [0, 1, 2], [0, 1]),
        ({"operation": "unknown"}, [0, 0, 2], [0, 1]),
    ]:
        altered = dict(sample, **changes, review="r2")
        assert schedule([sample, dict(sample, review="r1"), altered]) == expected
        assert schedule([altered, dict(altered, review="r3")]) == identical_pair
    # A matching prefix can end in a match, a failed retry or a conflict.
    # This deliberately demonstrates why this is retrospective only.
    for edit, expected in [({}, [0, 0]), ({"status": "timeout"}, [0, 1]), ({"result": "B"}, [0, 1])]:
        pair = [sample, dict(sample, **edit, review="r1")]
        assert schedule(pair) == expected
        modules["fanout"]["audit"](pair, expected)
    for invalid in [[sample, sample], [{}], [sample] * 4097]:
        try:
            schedule(invalid)
        except ValueError:
            continue
        raise AssertionError("Invalid review set accepted")
    summaries["retrospective_prefix_worlds"] = 3
    return summaries


def result():
    if sys.version_info[:2] != (3, 12) or not __debug__:
        raise RuntimeError("Use Python 3.12 with assertions enabled")
    owners = json.loads(bounded(HERE / "Owners.json"))
    paths = {r["id"]: r["file"] for r in owners}
    expected = set("routing history sources identity freshness failures fanout barriers oracle mutation bounds causality critic".split())
    assert set(paths) == expected and len(owners) == len(set(paths.values())) == 13
    assert all(r["task"].strip() and (r["id"] == "routing" or r["file"].startswith(r["id"] + "/")) for r in owners)
    proofs = {*paths.values(), "critic/check.py", "verify.py", "Scope.md", "Owners.json", "oracle/Review.md",
              "FirstVerifier.txt", "Review.md"}
    hashes = {}
    for name in sorted(proofs):
        file = HERE / name
        assert file.resolve().is_relative_to(HERE)
        raw = bounded(file)
        hashes[name] = sha256(raw).hexdigest()
        if name.endswith(".md"):
            links(file)
    modules = {key: run_path(str(HERE / name)) for key, name in paths.items() if name.endswith(".py")}
    modules["critic"] = run_path(str(HERE / "critic/check.py"))
    return {
        "task": "PIP-441", "decision": "Keep every review. No verified reduction in evaluation slots.",
        "authority": False, "archive": replay(modules), "fictional_tests_only": tests(modules),
        "source_sha256": PINS, "proof_sha256": hashes,
    }


def links(file):
    for target in re.findall(r"\]\(([^)]+)\)", bounded(file).decode("utf-8")):
        linked = (file.parent / target).resolve()
        assert linked.is_relative_to(LAB) and linked.is_file(), (file.name, target)


if __name__ == "__main__":
    current = result()
    assert bounded(HERE / "Result.json") == (json.dumps(current, sort_keys=True, indent=2) + "\n").encode()
    print("PIP-441 verified. 151/151 reviews retained, 60 cycles, 0 verified savings. Actual calls unknown.")
