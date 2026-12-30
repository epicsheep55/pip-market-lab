"""Read-only hub builder and end-to-end local verifier for PIP-250."""
from datetime import datetime, UTC
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import pilot
STRESS = "46b3593a0e60681513dcf6d698fd2da1dfd6d73eae247b287c4e780af55c36bd"
REVIEW = "9791bf14c4faed44b22d01c2949d8c53295632c0128bfbf4e52d8b5a44d42542"


def digest(name):
    return sha256((ROOT / name).read_bytes()).hexdigest()


def hub():
    assert digest("stress/Results.json") == STRESS and digest("independent/Checked.json") == REVIEW
    stress = json.loads((ROOT / "stress/Results.json").read_bytes())
    check = json.loads((ROOT / "independent/Checked.json").read_bytes())
    raw = pilot.HISTORY.read_bytes()
    real = pilot.run(raw)
    assert pilot.canonical(real) == (ROOT / "Historical.json").read_bytes()
    assert pilot.canonical(pilot.compact(real)) == (ROOT / "Summary.json").read_bytes()
    assert real["mode"] == "historical" and stress["mode"] == "synthetic"
    index = {r["pool"]: n for n, r in enumerate(json.loads(raw)["shortlist"], 1)}
    queue = [dict(rank=r["rank"], lane=r["lane"], source_rank=index[r["pool"]],
                  quote=r["quote"], ambiguous_symbol=r["ambiguous_symbol"])
             for r in real["queue"]]
    reference = json.loads((ROOT / "independent/Expected.json").read_bytes())["requests"]
    assert [{k: item[k] for k in ("source_rank", "lane", "quote", "ambiguous_symbol")}
            for item in queue] == [{k: v for k, v in item.items() if k != "lane_rank"} for item in reference]
    memory = pilot.run(raw, memory=pilot.canonical(real["memory"]))["counts"]
    tested, times = stress["evidence"], stress["summary"]
    return {
        "study": "PIP-250", "research_only": True, "status": "evidence_missing",
        "default_workers": 1, "lanes": list(pilot.LANES),
        "historical": {
            "cutoff_utc": datetime.fromtimestamp(real["decision_ms"]/1000, UTC).isoformat(timespec="milliseconds"),
            "reported_upstream": real["upstream"], "local": real["counts"],
            "request_order": queue, "unchanged_records_held": memory["memory_held"],
            "approved": real["approvals"], "orders": real["orders"],
            "completed_sales": real["completed_sales"], "realized_net_micro": real["realized_net_micro"],
        },
        "synthetic": {
            "single_repeated_fixture": True, "local": tested["counts"],
            "unchanged_records_held": tested["replay_counts"]["memory_held"],
            "identical_decisions": tested["complete_decisions_identical"],
            "measured_pairs_after_initial": len(stress["paired_ns"]),
            "median_ms": {k: n/1_000_000 for k, n in times["median_ns"].items()},
            "maximum_ms": {k: n/1_000_000 for k, n in times["maximum_ns"].items()},
            "parallel_wins": times["parallel_wins"], "speed_test_passed": times["stress_benefit"],
        },
        "review": {"initial_failure_reproduced": check["initial_failure_reproduced"],
                   "fixed_untimed_boundary": check["updated_watermark"],
                   "historical": check["historical"]},
        "sha256": {f: digest(f) for f in ("Summary.json", "Historical.json", "independent/Checked.json",
                                          "stress/Results.json", "pilot.py", "Plan.md")},
    }


def encode(value):
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()


def check():
    assert (ROOT / "Hub.json").read_bytes() == encode(hub())
    receipt = json.loads((ROOT / "Release.json").read_bytes())
    for relative, pin in receipt["artifacts"].items():
        assert digest(relative) == pin, relative
    links = 0
    for guide in ROOT.rglob("*.md"):
        for link in re.findall(r"\]\(([^)\n]+)\)", guide.read_text(encoding="utf-8")):
            if "://" not in link:
                assert (guide.parent / link.split("#", 1)[0]).is_file(), (guide.name, link)
                links += 1
    for cmd in (["tests.py"], ["sample.py"], ["independent/verify.py", "check"],
                ["stress/bench.py", "check", STRESS]):
        result = subprocess.run([sys.executable, "-B", "-I", "-S", *cmd],
                                cwd=ROOT, capture_output=True, timeout=120)
        if result.returncode:
            sys.stderr.buffer.write(result.stderr)
            raise SystemExit("Check failed in " + cmd[0])
        print("Verified", cmd[0])
    print("Verified", len(receipt["artifacts"]), "artifacts and", links, "local links")
    print("Release SHA-256", digest("Release.json"))


if __name__ == "__main__":
    if not __debug__ or sys.version_info[:2] != (3, 12):
        raise SystemExit("Use Python 3.12 with assertions enabled")
    if sys.argv[1:] == ["check"]:
        check()
    elif sys.argv[1:] == ["hub"]:
        sys.stdout.buffer.write(encode(hub()))
    else:
        raise SystemExit("Use check or hub")
