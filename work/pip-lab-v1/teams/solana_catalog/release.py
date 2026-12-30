"""Seal and replay the offline PIP-237 release. No public or market operation."""
import hashlib
import json
from pathlib import Path
import re
import statistics
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
FREEZE = "07cbaad3ff10144aa670543e7852cab3f6030340504471e83c0827ac5b28e83b"
REVIEW = "50f794eaefdd2d4976c76d0904eabbb79906999d873699cc291966d377fd082f"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def raw(name):
    path = ROOT / name
    require(path.resolve() == path and path.is_relative_to(ROOT) and path.is_file(), "file")
    return path.read_bytes()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check_files():
    content = raw("Freeze.json")
    require(sha(content) == FREEZE, "wrong freeze")
    locked = json.loads(content)
    require(locked["market_calls"] == 0 and len(locked["executed"]) == 6, "scope")
    groups = ("inputs", "review", "ancillary")
    files = {k: v for group in groups for k, v in locked[group].items()}
    require(len(files) == sum(len(locked[g]) for g in groups), "repeated file")
    require(files["independent/Seal.json"] == REVIEW, "wrong independent source")
    for name, expected in files.items():
        require(sha(raw(name)) == expected, name)
    note = raw("README.md").decode("utf-8")
    require(FREEZE in note, "guide")
    for link in re.findall(r"\]\(([^)]+)\)", note):
        require((ROOT / link).resolve().is_relative_to(ROOT.parents[1]) and
                (ROOT / link).exists(), "missing guide reference")
    return dict(source_sha256=FREEZE, independent_sha256=REVIEW, frozen_files=len(files),
                guide_sha256=sha(raw("README.md")), verifier_sha256=sha(raw("release.py")))


def replay(script, args, expected):
    completed = subprocess.run([sys.executable, "-B", "-I", "-S", str(ROOT / script), *args],
                               cwd=ROOT, capture_output=True, check=True, timeout=180)
    require(completed.stdout.decode("ascii").strip() == expected, "unexpected proof")


def evidence():
    locked = check_files()
    replay("preflight.py", ("check", FREEZE), "matched " + FREEZE)
    replay("independent/seal.py", ("verify",), "seal " + REVIEW)
    bench = json.loads(raw("Generated.json"))
    proof = bench["proof"]
    require(proof["iterations"] == len(bench["elapsed_ns"]) == 9 and
            bench["median_ms"] == round(statistics.median(bench["elapsed_ns"]) / 1e6, 3)
            == 191.472, "timing")
    require(proof["calls"] == proof["attempted_swaps"] == 0 and
            proof["rows"] == 2000 == proof["eligible_pools"] + sum(proof["exclusions"].values())
            and proof["eligible_pools"] == 1150 and proof["unique_bases"] == 850 and
            proof["shortlisted"] == 20, "local counts")
    checked = json.loads(raw("independent/Matched-1dc2bb3c42eb.json"))
    require(checked["pin"] == REVIEW and checked["synthetic"] is True and
            checked["differences"] == checked["external_calls"] == 0 and
            checked["checks"] == 543 and checked["combined"]["rows"] == 2000 and
            checked["combined"]["unique_bases"] == checked["combined"]["mints_with_shared_symbol"]
            == checked["combined"]["reported_time_unknown"] == 1379, "independent counts")
    require(locked == check_files(), "drift")
    return dict(**locked, experiment="PIP-237", scope="Frozen offline preflight and guide only",
                python=proof["python"], local_iterations=proof["iterations"],
                local_median_ms=bench["median_ms"], local_base_mints=proof["unique_bases"],
                independent_comparisons=checked["checks"],
                independent_base_mints=checked["combined"]["unique_bases"],
                market_requests_by_verifier=0, authority_to_trade=False)


def main(args):
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and __debug__ and sys.version_info[:3] == (3, 12, 16), "use Python 3.12.16 -B -I -S")
    write = args == ["seal"]
    require(write or (len(args) == 2 and args[0] == "check" and
            re.fullmatch("[a-f0-9]{64}", args[1])), "seal or check RELEASE_SHA256")
    target = ROOT / "Release.json"
    require(target.resolve() == target, "release path")
    if not write:
        require(sha(raw(target.name)) == args[1], "wrong release")
    payload = (json.dumps(evidence(), sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
    if write:
        with target.open("xb") as out:
            out.write(payload)
    require(raw(target.name) == payload, "release differs")
    print("offline_release", sha(payload))


if __name__ == "__main__":
    main(sys.argv[1:])
