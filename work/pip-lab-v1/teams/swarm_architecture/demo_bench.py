"""Manual, paired measurements on in-memory invented batches, PIP-234."""
from datetime import UTC, datetime
from pathlib import Path
import json
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from benchmark import HERE, RUNS, checksum, encode, results, require, write
from demo import CASES, prepare, pool, evaluate

SEAL = HERE / "DemoSeal.json"
RECEIPT = HERE / "DemoBench.json"
SEAT = "92c6b1951f2f354fed9c53ca817ec5ae34593b90b174712b6d89512621c84d76"
MODES = ("direct", "threads")


def pins():
    names = ("DemoPlan.md", "demo.py", "demo_bench.py", "seat.py", "Seat.json",
             "SeatSeal.json", "benchmark.py", "screen.py", "invented.py", "preview.py")
    found = {name: checksum((HERE / name).read_bytes()) for name in names}
    require(found["Seat.json"] == SEAT, "changed references")
    return found


def paired(case, expected, prior):
    batches, data = prepare(20000, case, "normal", "repeat", 12, range(RUNS))
    ns = {mode: [] for mode in MODES}
    digests, initial = [], {}
    with pool(4) as executor:
        for i in range(-1, RUNS):
            turn = max(i, 0)
            pair = []
            for mode in (MODES if turn % 2 == 0 else MODES[::-1]):
                start = time.perf_counter_ns()
                result, status = evaluate(batches, data, turn,
                                          None if mode == "direct" else executor)
                elapsed = time.perf_counter_ns() - start
                digest = checksum(encode(result))
                require(status == "replaced" and digest == expected[turn], "decision mismatch")
                require(sum(p["asset"] not in data["last"] for p in result["shortlist"]) == 1,
                        "expected one previously unseen name")
                if i < 0:
                    initial[mode] = elapsed if prior is None else prior["initial_ns"][mode]
                    require(type(initial[mode]) is int and initial[mode] > 0, "initial time")
                else:
                    ns[mode].append(elapsed if prior is None else prior["samples_ns"][mode][i])
                pair.append((result, status))
            require(pair[0] == pair[1], "modes differ")
            if i >= 0:
                digests.append(digest)
    stats = {mode: {k: v for k, v in results(ns[mode]).items() if k != "within_second"}
             for mode in MODES}
    wins = sum(t < d for t, d in zip(ns["threads"], ns["direct"], strict=True))
    ties = sum(t == d for t, d in zip(ns["threads"], ns["direct"], strict=True))
    print(case, stats, "threads faster", wins, "ties", ties, flush=True)
    return dict(rows=20000, case=case, batches=len(batches), initial_ns=initial,
                samples_ns=ns, summary_ns=stats, threads_faster=wins, ties=ties,
                decision_sha256=digests)


def run(pin, old=None):
    def check():
        raw = SEAL.read_bytes()
        require(checksum(raw) == pin and json.loads(raw)["files"] == pins(), "method changed")
    check()
    references = json.loads((HERE / "Seat.json").read_bytes())
    by_case = {r["case"]: r["decision_sha256"] for r in references["records"] if r["rows"] == 20000}
    at = datetime.now(UTC).isoformat() if old is None else old["began_utc"]
    rows = [paired(case, by_case[case], None if old is None else old["records"][i])
            for i, case in enumerate(CASES)]
    check()
    end = datetime.now(UTC).isoformat() if old is None else old["ended_utc"]
    benefit = all(r["summary_ns"]["threads"][k] < r["summary_ns"]["direct"][k]
                  for r in rows for k in ("median", "p95"))
    return dict(research_only=True, synthetic=True, seal=pin, clock="perf_counter_ns",
                python=list(sys.version_info[:3]) if old is None else old["python"],
                began_utc=at, ended_utc=end, samples_per_mode=RUNS, thread_limit=4,
                records=rows, consistent_thread_advantage=benefit)


if __name__ == "__main__":
    require(sys.version_info[:2] == (3, 12) and __debug__ and sys.flags.isolated
            and sys.flags.no_site and sys.dont_write_bytecode, "Python 3.12 -B -I -S")
    args = sys.argv[1:]
    if args == ["seal"]:
        print(write(SEAL, dict(utc=datetime.now(UTC).isoformat(), files=pins())))
    elif len(args) == 2 and args[0] == "run":
        require(not RECEIPT.exists(), "receipt already exists")
        print("receipt", write(RECEIPT, run(args[1])))
    elif len(args) == 2 and args[0] == "check":
        raw = RECEIPT.read_bytes()
        require(checksum(raw) == args[1], "changed receipt")
        saved = json.loads(raw)
        require(raw == encode(run(saved["seal"], saved)), "mismatch")
        print("verified")
    else:
        raise SystemExit("seal | run <seal hash> | check <receipt hash>")
