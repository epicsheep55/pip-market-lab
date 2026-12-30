"""PIP-470. Three one-cell synthetic endpoint tests, with no price inputs."""

from decimal import Decimal as D
from hashlib import sha256
from itertools import product
from pathlib import Path
import json
import runpy


ENDPOINT = Path(__file__).resolve().parents[3] / "ideas/next/critic/endpoint.py"
DIGEST = "e5247eb31066bf0fb8ea70b19aa664369e4fbd4a2dd71298dacaf4f90fbcc6f7"
ARMS = tuple(product(("kucoin", "binance"), (0, 200)))
BLOCK = 2184
POSITIVE, ZERO = D("0.01"), D("0.00")


def require(ok, label):
    if not ok:
        raise ValueError(f"Synthetic endpoint mismatch: {label}")


def fixture(test):
    """Use the last 25 (or all 28) available 72-hour slots in each block."""
    rows = []
    for block in range(4):
        slots = 28 if block == 3 and test == "fourth_refusal" else 25
        for i in range(slots):
            d = (block + 1) * BLOCK - (slots - i) * 78
            for j, (feed, micro) in enumerate(ARMS):
                status, net = "sold", POSITIVE
                if block == 3:
                    if test == "last_refusal" and i == 24 and j == 3:
                        net = ZERO
                    elif test == "fourth_refusal" and i == 24 + j:
                        net = ZERO
                        if j < 3:
                            status = "open_refusal"
                    elif test == "one_positive" and i not in (0, 24):
                        net = ZERO
                rows.append(dict(d=d, symbol="BNB", hours=72, feed=feed, micro=micro,
                                 status=status, net=net))
    return rows


def measure(check, rows):
    passed, floors, counts = check(rows)
    last = [r for r in rows if r["d"] >= 3 * BLOCK]
    groups = [last[i:i + 4] for i in range(0, len(last), 4)]
    contributions = [min(r["net"] for r in g) for g in groups]
    closed = [sum(g[i]["status"] == "sold" for g in groups) for i in range(4)]
    joint = sum(all(r["status"] == "sold" for r in g) for g in groups)
    protected = sum(contributions) - max(ZERO, max(contributions))
    require(counts == (25, 25, 25, joint) and floors[-1] == sum(contributions), "endpoint counts")
    require(passed == (joint >= 25 and protected > 0), "endpoint verdict")
    return dict(passed=passed, joint_counts=list(counts), final_admissions=len(groups),
                final_sold_per_arm=closed, final_positive_decisions=sum(x > 0 for x in contributions),
                final_minima_sum=str(floors[-1]), final_after_best=str(protected))


def verify():
    require(sha256(ENDPOINT.read_bytes()).hexdigest() == DIGEST, "endpoint changed")
    check = runpy.run_path(str(ENDPOINT))["check"]
    results = {}
    for test in ("last_refusal", "fourth_refusal", "one_positive"):
        baseline = fixture(test)
        row = baseline[-1]
        require(row["d"] == 8658 and row["d"] + 73 < 8736 <= row["d"] + 6 + 73,
                "final feasible appointment")
        field, value = ("net", ZERO) if test == "one_positive" else ("status", "open_refusal")
        altered = [dict(r) for r in baseline]
        altered[-1][field] = value
        require(sum(r[k] != t[k] for r, t in zip(baseline, altered, strict=True) for k in r) == 1,
                "one cell only")
        before, after = measure(check, baseline), measure(check, altered)
        require(before["passed"] and not after["passed"], test)
        if test == "one_positive":
            require(before["joint_counts"] == after["joint_counts"] == [25] * 4
                    and before["final_positive_decisions"] == 2 and after["final_positive_decisions"] == 1
                    and D(after["final_minima_sum"]) > 0 and D(after["final_after_best"]) == 0, test)
        else:
            require(before["joint_counts"] == [25] * 4 and after["joint_counts"] == [25, 25, 25, 24]
                    and before["final_minima_sum"] == after["final_minima_sum"]
                    and before["final_after_best"] == after["final_after_best"]
                    and D(after["final_after_best"]) > 0, test)
        results[test] = dict(field=field, old=str(row[field]), new=str(value), before=before, after=after)
    require(results["fourth_refusal"]["after"]["final_sold_per_arm"] == [27] * 4, "per-arm trap")
    return dict(synthetic=True, fresh_sales=0, changed_D=8658, changed_arm=["binance", 200],
                arm_order=[list(k) for k in ARMS], tests=results)


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
