"""Preselection stall, tested separately from a stall while queuing."""
from pathlib import Path
from hashlib import sha256
import runpy


HERE = Path(__file__).resolve().parent
REVISION = HERE / "selector_v4.txt"
PROOF = HERE.parents[1] / "opportunity/lead/third/reference_rate.py"


def matrix(selector, proof=None):
    trial, require = runpy.run_path(str(HERE / "review.py"))["setup"](selector, proof)
    cases = {}
    # Observation 910.5, response 999.0. At the response the pool age is 88.5s.
    # Receipt clocks are only used when their timestamps postdate the pool mark.
    for source in ("price", "mint", "both"):
        for elapsed in (1_000_000_000, 1_499_999_999, 1_500_000_000, 1_500_000_001, 5_000_000_000):
            guard = trial("pool", previous=elapsed, earlier=source)
            if guard:
                require(guard(), "admitted then refused at the same time")
            cases[f"{source}/{elapsed}"] = (guard is not None, elapsed <= 1_500_000_000)
        guard = trial("pool", previous=1_500_000_000, earlier=source)
        require(guard is not None, "inclusive edge")
        cases[f"{source}/review_after_one_ns"] = (guard(elapsed=1), False)
    return cases


def baseline():
    if sha256(REVISION.read_bytes()).hexdigest() != "207346d74c055f5f9a91cba85fbd2e4891b4d8200905d387ccc3976366472c8f":
        raise ValueError("changed fourth revision")
    if sha256(PROOF.read_bytes()).hexdigest() != "be9b08682398f9384b8e23516e9bde22ca39cb85bab9dff3004bcaa877e3cc0e":
        raise ValueError("original proof changed")
    results = matrix(REVISION, PROOF)
    bad = [name for name, (got, required) in results.items() if got != required]
    if len(bad) != 9 or not all(got for got, _ in results.values()):
        raise ValueError(("baseline changed", bad))
    return dict(cases=len(results), original_misses=len(bad), missed_cases=bad)


def check():
    original = baseline()
    # Hold the selector constant to attribute the correction to the proof code.
    fixed_proof = matrix(REVISION)
    current = matrix(HERE.parent / "select_preview.py")
    for label, results in (("proof only", fixed_proof), ("both current", current)):
        bad = [name for name, (got, required) in results.items() if got != required]
        if bad or len(results) != original["cases"]:
            raise ValueError((label, bad))
    return dict(original_invalid_acceptances=original["original_misses"],
                corrected_by_proof_alone=True, cases=len(current),
                accepted=sum(a for a, _ in current.values()),
                refused=sum(not a for a, _ in current.values()), real_requests=0)


if __name__ == "__main__":
    print(check())
