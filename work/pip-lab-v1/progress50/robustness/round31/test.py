"""PIP-344 offline replication and independent comparisons."""
from decimal import Decimal as D
from pathlib import Path
from random import Random
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import design
import placebo


class Toy:
    def __init__(self, total):
        self.total = total

    def unrank(self, rank):
        assert 0 <= rank < self.total
        return (rank,)


def exercise():
    def evaluate(path):
        return None if path[0] % 7 == 0 else path[0]
    # In an exhaustive comparison every rank, even a rejected one, is visited once.
    for size in (11, 8192):
        paths, net, flags, _ = design.sample(Toy(size), "toy", evaluate)
        assert flags["exhaustive"] and flags["attempts"] == size
        assert net == [i for i in range(size) if i % 7] == [p[0] for p in paths]
    # Compare the complete retained sequence with a second deterministic driver.
    size = 8193
    paths, net, flags, _ = design.sample(Toy(size), "toy", evaluate)
    rng = Random("toy")
    stream = [rng.randrange(size) for _ in range(flags["attempts"])]
    assert not flags["exhaustive"] and flags["excluded"] > 0
    assert net == [i for i in stream if i % 7] and len(paths) == 8192
    assert len(set(paths)) < 8192
    for size in (0, 1, 10000):
        try:
            design.sample(Toy(size), "impossible", lambda _: None)
        except ValueError:
            continue
        raise AssertionError("unfunded schedules accepted")
    print("Exhaustive and replacement sampling, refusals and exhaustion verified")


def workers():
    for script in [HERE/x/"test.py" for x in design.OWNERS] + [HERE/"critic/test_moments.py"]:
        result = subprocess.run([sys.executable, "-B", "-I", "-S", script.name], cwd=script.parent,
                                text=True, capture_output=True, errors="replace", timeout=120)
        if result.returncode:
            raise RuntimeError((script.name, result.stdout, result.stderr))
        print(script.relative_to(HERE), "verified")


def controls(rows, details):
    assert len(rows) == len(details["comparisons"]) == 16
    assert not details["new_observations"] and not details["live_eligible"]
    assert details["reuse"]["restart_only"] == 0 and details["reuse"]["distinct"] == 108
    assert sum(r["draws"] for r in rows) == 121680
    for r in rows:
        name = "|".join(r[k] for k in ("window", "feed", "micro", "design"))
        side = details["comparisons"][name]
        original, peer, mean = map(D, (r["daily_net"], r["peer_net"], r["mean"]))
        assert abs(original + D(r["daily_to_mean"]) + D(r["peer_minus_mean"]) - peer) < D("1e-45")
        assert r["excluded"] == 0 and int(side["distribution"]["wins"]) == r["cash_wins"]
        assert r["exhaustive"] == (r["window"] == "restart" and r["design"] == "ordered")
        if r["window"] == "restart":
            exact = D(r["exact_mean_if_funded"])
            assert side["independent"]["all_funded"]
            assert D(r["peer_hours"]) == D(r["mean_hours"]) == 336
            assert original < peer < 0 and exact < 0
            if r["design"] == "ordered":
                assert exact == mean < peer and r["cash_wins"] == 0
                assert D(side["coins"]["other_delta"]) < 0
                assert side["overlap"]["same"] == side["distribution"]["ties"] == 1
            else:
                assert peer < mean and peer < exact
        else:
            assert mean < peer < original and r["sales"] == 97


def review_checks(rows):
    data = {(r["window"], r["feed"], r["micro"], r["design"]): r for r in rows}
    count = 0
    for line in (HERE/"Review.md").read_text(encoding="utf-8").splitlines():
        if line.startswith(("| Full |", "| Restart |")):
            w, f, m, *numbers = [s.strip().replace("−", "-") for s in line.split("|")[1:-1]]
            k = w.lower(), f.lower(), {"Base": "0", "Extra": "200"}[m]
            first, second = (data[(*k, d)] for d in design.DESIGNS)
            def reference(r):
                return r["exact_mean_if_funded"] if k[0] == "restart" else r["mean"]
            values = (first["daily_net"], first["peer_net"], reference(first), reference(second))
            assert [D(x) for x in numbers] == [round(D(y) * 100, 2) for y in values], line
            count += len(numbers)
    assert count == 32
    for f in HERE.rglob("*.md"):
        for name in re.findall(r"\]\(([^)]+)\)", f.read_text(encoding="utf-8")):
            assert (f.parent / name).is_file(), (f, name)
    print("Verified 32 display values and local evidence links")


if __name__ == "__main__":
    design.guard()
    exercise()
    workers()
    rows, details = placebo.check()
    controls(rows, details)
    placebo.publish(rows, details)
    review_checks(rows)
